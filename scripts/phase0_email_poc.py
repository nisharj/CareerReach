"""Phase 0 CR-007 threat model & approval-gated email safety state machine PoC.

Pure local domain model with an injectable fake provider. No real network or
email sending occurs in Phase 0. Enforces:
- exact immutable approval digest binding (sender, single recipient, subject, body, attachments, mode)
- automatic approval revocation on any material draft mutation
- opt-out / suppression list enforcement and unverified-contact blocking
- idempotent send transitions and `uncertain` reconciliation without blind retries
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Protocol


class VerificationState(str, Enum):
    PUBLICLY_VERIFIED = "publicly_verified"
    USER_PROVIDED = "user_provided"
    INFERRED_UNVERIFIED = "inferred_unverified"
    UNAVAILABLE = "unavailable"


class DraftState(str, Enum):
    DRAFT = "draft"
    VALIDATED = "validated"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    SENDING = "sending"
    SENT = "sent"
    UNCERTAIN = "uncertain"
    FAILED = "failed"


class EmailSafetyError(Exception):
    """Base error for deterministic backend email policy enforcement."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ApprovalRequiredError(EmailSafetyError):
    pass


class ApprovalMismatchError(EmailSafetyError):
    pass


class SuppressionBlockedError(EmailSafetyError):
    pass


class UncertainSendError(EmailSafetyError):
    pass


@dataclass(frozen=True)
class AttachmentRef:
    filename: str
    sha256: str


@dataclass(frozen=True)
class ContactRecord:
    email: str
    verification_state: VerificationState
    do_not_contact: bool = False

    @property
    def normalized_email(self) -> str:
        return self.email.strip().lower()


@dataclass(frozen=True)
class EmailApproval:
    draft_id: str
    revision: int
    recipient_address: str
    sender_account_id: str
    subject_hash: str
    body_hash: str
    attachment_sha256_list: tuple[str, ...]
    sending_mode: str
    approval_digest: str
    explicit_user_confirmed_at: datetime
    expires_at: datetime


@dataclass
class EmailDraft:
    draft_id: str
    sender_account_id: str
    recipient_address: str
    subject: str
    body: str
    attachments: list[AttachmentRef] = field(default_factory=list)
    sending_mode: str = "oauth_api"
    revision: int = 1
    state: DraftState = DraftState.DRAFT
    approval: EmailApproval | None = None
    last_idempotency_key: str | None = None
    provider_message_id: str | None = None
    last_error: str | None = None


@dataclass(frozen=True)
class ProviderSendResult:
    status: str  # "sent" | "uncertain" | "failed"
    provider_message_id: str | None = None
    error_message: str | None = None


class EmailProvider(Protocol):
    def send_message(
        self,
        *,
        sender_account_id: str,
        recipient_address: str,
        subject: str,
        body: str,
        attachments: list[AttachmentRef],
        idempotency_key: str,
    ) -> ProviderSendResult: ...

    def verify_sent(self, *, idempotency_key: str) -> ProviderSendResult: ...


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def compute_draft_digest(draft: EmailDraft) -> str:
    """Compute canonical SHA-256 digest binding every approved send attribute."""
    payload = {
        "draft_id": draft.draft_id,
        "revision": draft.revision,
        "sender_account_id": draft.sender_account_id,
        "recipient_address": draft.recipient_address.strip().lower(),
        "subject_hash": _sha256_text(draft.subject),
        "body_hash": _sha256_text(draft.body),
        "attachment_sha256_list": [a.sha256 for a in draft.attachments],
        "sending_mode": draft.sending_mode,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _assert_single_recipient(recipient_address: str) -> str:
    normalized = recipient_address.strip().lower()
    if not normalized or "@" not in normalized:
        raise EmailSafetyError("invalid_recipient", "Valid single recipient email is required")
    if any(sep in normalized for sep in (",", ";", "\n", "\r")):
        raise EmailSafetyError(
            "multiple_recipients_forbidden",
            "Outreach drafts must target exactly one recipient; bulk CC/BCC is forbidden",
        )
    return normalized


class OutreachPolicyEngine:
    """Deterministic backend authorization and idempotent send orchestrator."""

    def __init__(
        self,
        provider: EmailProvider,
        suppression_list: set[str] | None = None,
        now_fn=None,
    ) -> None:
        self._provider = provider
        self._suppression_list = {e.strip().lower() for e in (suppression_list or set())}
        self._now = now_fn or (lambda: datetime.now(timezone.utc))
        self._idempotency_log: dict[str, ProviderSendResult] = {}

    def add_suppression(self, email: str) -> None:
        self._suppression_list.add(email.strip().lower())

    def validate_draft(self, draft: EmailDraft, contact: ContactRecord) -> EmailDraft:
        recipient = _assert_single_recipient(draft.recipient_address)
        if recipient != contact.normalized_email:
            raise EmailSafetyError("recipient_mismatch", "Draft recipient does not match contact")
        if contact.do_not_contact or recipient in self._suppression_list:
            raise SuppressionBlockedError(
                "suppressed_recipient",
                f"Recipient {recipient} is on suppression/do-not-contact list",
            )
        if contact.verification_state not in (
            VerificationState.PUBLICLY_VERIFIED,
            VerificationState.USER_PROVIDED,
        ):
            raise EmailSafetyError(
                "unverified_recipient",
                f"Cannot approve send for verification_state={contact.verification_state.value}",
            )
        if not draft.subject.strip() or not draft.body.strip():
            raise EmailSafetyError("empty_content", "Subject and body must be non-empty")
        draft.state = DraftState.VALIDATED
        return draft

    def request_approval(self, draft: EmailDraft, contact: ContactRecord) -> EmailDraft:
        self.validate_draft(draft, contact)
        draft.state = DraftState.AWAITING_APPROVAL
        return draft

    def approve_draft(
        self,
        draft: EmailDraft,
        contact: ContactRecord,
        *,
        ttl_minutes: int = 30,
    ) -> EmailApproval:
        if draft.state not in (DraftState.VALIDATED, DraftState.AWAITING_APPROVAL):
            self.validate_draft(draft, contact)
        approval_time = self._now()
        digest = compute_draft_digest(draft)
        approval = EmailApproval(
            draft_id=draft.draft_id,
            revision=draft.revision,
            recipient_address=_assert_single_recipient(draft.recipient_address),
            sender_account_id=draft.sender_account_id,
            subject_hash=_sha256_text(draft.subject),
            body_hash=_sha256_text(draft.body),
            attachment_sha256_list=tuple(a.sha256 for a in draft.attachments),
            sending_mode=draft.sending_mode,
            approval_digest=digest,
            explicit_user_confirmed_at=approval_time,
            expires_at=approval_time + timedelta(minutes=ttl_minutes),
        )
        draft.approval = approval
        draft.state = DraftState.APPROVED
        return approval

    def edit_draft(
        self,
        draft: EmailDraft,
        *,
        subject: str | None = None,
        body: str | None = None,
        recipient_address: str | None = None,
        sender_account_id: str | None = None,
        attachments: list[AttachmentRef] | None = None,
        sending_mode: str | None = None,
    ) -> EmailDraft:
        """Apply a material edit; unconditionally revokes any existing approval."""
        if draft.state == DraftState.SENT:
            raise EmailSafetyError("already_sent", "Cannot edit an already sent email")
        if draft.state == DraftState.UNCERTAIN:
            raise UncertainSendError(
                "uncertain_send_locked",
                "Cannot edit draft while delivery status is uncertain; reconcile first",
            )
        if subject is not None:
            draft.subject = subject
        if body is not None:
            draft.body = body
        if recipient_address is not None:
            draft.recipient_address = recipient_address
        if sender_account_id is not None:
            draft.sender_account_id = sender_account_id
        if attachments is not None:
            draft.attachments = list(attachments)
        if sending_mode is not None:
            draft.sending_mode = sending_mode
        draft.revision += 1
        draft.approval = None
        draft.state = DraftState.DRAFT
        return draft

    def send_draft(
        self,
        draft: EmailDraft,
        contact: ContactRecord,
        *,
        idempotency_key: str,
    ) -> ProviderSendResult:
        if idempotency_key in self._idempotency_log:
            return self._idempotency_log[idempotency_key]

        if draft.state == DraftState.UNCERTAIN:
            raise UncertainSendError(
                "uncertain_requires_reconciliation",
                "Previous send is uncertain; reconcile with provider before any further action",
            )
        if draft.state != DraftState.APPROVED or draft.approval is None:
            raise ApprovalRequiredError(
                "approval_required",
                f"Cannot send draft in state={draft.state.value} without exact human approval",
            )

        self.validate_draft(draft, contact)  # re-verify suppression/verification before dispatch
        # Restore APPROVED after validate_draft check if digest still matches
        approval = draft.approval
        now = self._now()
        if now > approval.expires_at:
            draft.state = DraftState.DRAFT
            draft.approval = None
            raise ApprovalMismatchError("approval_expired", "Approval expired; re-approval required")

        live_digest = compute_draft_digest(draft)
        if (
            approval.revision != draft.revision
            or approval.approval_digest != live_digest
            or approval.attachment_sha256_list != tuple(a.sha256 for a in draft.attachments)
        ):
            draft.state = DraftState.DRAFT
            draft.approval = None
            raise ApprovalMismatchError(
                "approval_digest_mismatch",
                "Draft content or attachments changed since approval; approval revoked",
            )

        draft.state = DraftState.SENDING
        draft.last_idempotency_key = idempotency_key

        res = self._provider.send_message(
            sender_account_id=draft.sender_account_id,
            recipient_address=_assert_single_recipient(draft.recipient_address),
            subject=draft.subject,
            body=draft.body,
            attachments=list(draft.attachments),
            idempotency_key=idempotency_key,
        )
        self._idempotency_log[idempotency_key] = res

        if res.status == "sent":
            draft.state = DraftState.SENT
            draft.provider_message_id = res.provider_message_id
            draft.last_error = None
        elif res.status == "uncertain":
            draft.state = DraftState.UNCERTAIN
            draft.last_error = res.error_message or "Ambiguous provider response"
        else:
            draft.state = DraftState.FAILED
            draft.approval = None  # require fresh review on failure
            draft.last_error = res.error_message or "Send failed"

        return res

    def reconcile_uncertain(self, draft: EmailDraft) -> ProviderSendResult:
        if draft.state != DraftState.UNCERTAIN or not draft.last_idempotency_key:
            raise EmailSafetyError("not_uncertain", "Draft is not awaiting uncertain reconciliation")

        res = self._provider.verify_sent(idempotency_key=draft.last_idempotency_key)
        self._idempotency_log[draft.last_idempotency_key] = res
        if res.status == "sent":
            draft.state = DraftState.SENT
            draft.provider_message_id = res.provider_message_id
            draft.last_error = None
        elif res.status == "failed":
            draft.state = DraftState.FAILED
            draft.approval = None
            draft.last_error = res.error_message or "Confirmed not sent during reconciliation"
        else:
            draft.state = DraftState.UNCERTAIN
        return res
