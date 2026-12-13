import { expect, it } from 'vitest'

import { consumeTaskStream } from './agentStream'

it('reassembles split frames and reads a terminal task snapshot', async () => {
  const encoder = new TextEncoder()
  const chunks = [
    ': keep-alive\n\nevent: response.delta\nda',
    'ta: {"id":"one","status":"running","partial":"Plan"}\n\n',
    'event: task.completed\ndata: {"id":"one","status":"completed","answer":"Plan."}\n\n',
  ]
  const stream = new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk))
      controller.close()
    },
  })
  const snapshots = []
  await consumeTaskStream(stream, (value) => snapshots.push(value))
  expect(snapshots.map((value) => value.status)).toEqual(['running', 'completed'])
  expect(snapshots[1].answer).toBe('Plan.')
})
