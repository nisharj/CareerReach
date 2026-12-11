"""Phase 0 CR-007 email safety state machine, approval binding, and idempotency tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from phase0_email_poc import (
    ApprovalMismatchError,
    ApprovalRequiredError,
    AttachmentRef,
    ContactRecord,
    DraftState,
    EmailDraft,
    EmailSafetyError,
    OutreachPolicyEngine,
    ProviderSendResult,
    SuppressionBlockedError,
    UncertainSendError,
    VerificationState,
)


class FakeEmailProvider:
    def __init__(self) -> None:
        self.sent_calls: list[dict] = []
        self.next_send_result = ProviderSendResult(status="sent", provider_message_id="msg-001")
        self.reconcile_result = ProviderSendResult(status="sent", provider_message_id="msg-001")

    def send_message(
        self,
        *,
        sender_account_id: str,
        recipient_address: str,
        subject: str,
        body: str,
        attachments: list[AttachmentRef],
        idempotency_key: str,
    ) -> ProviderSendResult:
        self.sent_calls.append(
            {
                "sender_account_id": sender_account_id,
                "recipient_address": recipient_address,
                "subject": subject,
                "body": body,
                "attachments": list(attachments),
                "idempotency_key": idempotency_key,
            }
        )
        return self.next_send_result

    def verify_sent(self, *, idempotency_key: str) -> ProviderSendResult:
        return self.reconcile_result


def _sample_contact(
    *,
    state: VerificationState = VerificationState.PUBLICLY_VERIFIED,
    do_not_contact: bool = False,
) -> ContactRecord:
    return ContactRecord(
        email="recruiter@company.example",
        verification_state=state,
        do_not_contact=do_not_contact,
    )


def _sample_draft() -> EmailDraft:
    return EmailDraft(
        draft_id="draft-1",
        sender_account_id="acct-gmail-1",
        recipient_address="recruiter@company.example",
        subject="Application for Backend Engineer",
        body="Hello, attached is my tailored resume.",
        attachments=[AttachmentRef(filename="resume_py.pdf", sha256="a" * 64)],
    )


def test_happy_path_requires_explicit_approval_and_sends_once() -> None:
    provider = FakeEmailProvider()
    engine = OutreachPolicyEngine(provider)
    contact = _sample_contact()
    draft = _sample_draft()

    engine.request_approval(draft, contact)
    assert draft.state == DraftState.AWAITING_APPROVAL

    approval = engine.approve_draft(draft, contact)
    assert draft.state == DraftState.APPROVED
    assert approval.recipient_address == "recruiter@company.example"

    res1 = engine.send_draft(draft, contact, idempotency_key="idem-1")
    res2 = engine.send_draft(draft, contact, idempotency_key="idem-1")
    assert res1.status == "sent"
    assert res2 == res1
    assert draft.state == DraftState.SENT
    assert draft.provider_message_id == "msg-001"
    assert len(provider.sent_calls) == 1


@pytest.mark.parametrize("prep_state", [DraftState.DRAFT, DraftState.VALIDATED, DraftState.AWAITING_APPROVAL])
def test_unapproved_send_rejected(prep_state: DraftState) -> None:
    provider = FakeEmailProvider()
    engine = OutreachPolicyEngine(provider)
    contact = _sample_contact()
    draft = _sample_draft()
    draft.state = prep_state

    with pytest.raises(ApprovalRequiredError):
        engine.send_draft(draft, contact, idempotency_key="idem-unapproved")
    assert len(provider.sent_calls) == 0


def test_material_edit_invalidates_approval() -> None:
    provider = FakeEmailProvider()
    engine = OutreachPolicyEngine(provider)
    contact = _sample_contact()
    draft = _sample_draft()

    engine.approve_draft(draft, contact)
    engine.edit_draft(draft, body="Updated body text")
    assert draft.state == DraftState.DRAFT
    assert draft.approval is None
    assert draft.revision == 2

    with pytest.raises(ApprovalRequiredError):
        engine.send_draft(draft, contact, idempotency_key="idem-edited")
    assert len(provider.sent_calls) == 0


def test_tampered_body_or_attachment_post_approval_rejected() -> None:
    provider = FakeEmailProvider()
    engine = OutreachPolicyEngine(provider)
    contact = _sample_contact()
    draft = _sample_draft()

    engine.approve_draft(draft, contact)
    # Simulate direct attachment mutation without going through edit_draft
    draft.attachments[0] = AttachmentRef(filename="resume_py.pdf", sha256="b" * 64)

    with pytest.raises(ApprovalMismatchError):
        engine.send_draft(draft, contact, idempotency_key="idem-tamper")
    assert draft.state == DraftState.DRAFT
    assert draft.approval is None
    assert len(provider.sent_calls) == 0


def test_expired_approval_rejected() -> None:
    now = [datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)]
    provider = FakeEmailProvider()
    engine = OutreachPolicyEngine(provider, now_fn=lambda: now[0])
    contact = _sample_contact()
    draft = _sample_draft()

    engine.approve_draft(draft, contact, ttl_minutes=15)
    now[0] = now[0] + timedelta(minutes=16)

    with pytest.raises(ApprovalMismatchError):
        engine.send_draft(draft, contact, idempotency_key="idem-expired")
    assert len(provider.sent_calls) == 0


def test_inferred_unverified_and_suppressed_and_multi_recipient_blocked() -> None:
    provider = FakeEmailProvider()
    engine = OutreachPolicyEngine(provider, suppression_list={"optout@company.example"})

    inferred = _sample_contact(state=VerificationState.INFERRED_UNVERIFIED)
    draft = _sample_draft()
    with pytest.raises(EmailSafetyError) as exc:
        engine.validate_draft(draft, inferred)
    assert exc.value.code == "unverified_recipient"

    suppressed = ContactRecord(
        email="optout@company.example",
        verification_state=VerificationState.PUBLICLY_VERIFIED,
    )
    draft_suppressed = EmailDraft(
        draft_id="d-2",
        sender_account_id="acct-1",
        recipient_address="optout@company.example",
        subject="Hi",
        body="Body",
    )
    with pytest.raises(SuppressionBlockedError):
        engine.validate_draft(draft_suppressed, suppressed)

    multi = EmailDraft(
        draft_id="d-3",
        sender_account_id="acct-1",
        recipient_address="a@example.com, b@example.com",
        subject="Hi",
        body="Body",
    )
    with pytest.raises(EmailSafetyError) as exc_multi:
        engine.validate_draft(
            multi,
            ContactRecord(
                email="a@example.com, b@example.com",
                verification_state=VerificationState.USER_PROVIDED,
            ),
        )
    assert exc_multi.value.code == "multiple_recipients_forbidden"


def test_uncertain_send_blocks_blind_retry_and_reconciles() -> None:
    provider = FakeEmailProvider()
    provider.next_send_result = ProviderSendResult(status="uncertain", error_message="Gateway timeout")
    engine = OutreachPolicyEngine(provider)
    contact = _sample_contact()
    draft = _sample_draft()

    engine.approve_draft(draft, contact)
    res = engine.send_draft(draft, contact, idempotency_key="idem-timeout")
    assert res.status == "uncertain"
    assert draft.state == DraftState.UNCERTAIN

    with pytest.raises(UncertainSendError):
        engine.send_draft(draft, contact, idempotency_key="idem-new-attempt")
    assert len(provider.sent_calls) == 1

    provider.reconcile_result = ProviderSendResult(status="sent", provider_message_id="msg-reconciled")
    reconciled = engine.reconcile_uncertain(draft)
    assert reconciled.status == "sent"
    assert draft.state == DraftState.SENT
    assert draft.provider_message_id == "msg-reconciled"
