import { useEffect, useState } from 'react'
import { api } from '@/api'

export async function consumeTaskStream(stream, onSnapshot) {
  const reader = stream.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) return
      buffer += value
      if (buffer.length > 131072) throw new Error('Invalid assistant stream.')
      let end
      while ((end = buffer.indexOf('\n\n')) >= 0) {
        const part = buffer.slice(0, end)
        buffer = buffer.slice(end + 2)
        const data = part.split('\n').find((line) => line.startsWith('data: '))
        if (data) onSnapshot(JSON.parse(data.slice(6)))
      }
    }
  } finally {
    reader.releaseLock()
  }
}

export function useTaskStream(id, onFinish) {
  const [snapshot, setSnapshot] = useState(null)
  const [error, setError] = useState(null)
  useEffect(() => {
    if (!id) return
    const controller = new AbortController()
    let reconnect
    setSnapshot(null)
    setError(null)
    async function connect() {
      let finished = false
      try {
        const body = await api.aiStream(id, controller.signal)
        setError(null)
        await consumeTaskStream(body, (value) => {
          setSnapshot(value)
          if (!['pending', 'running'].includes(value.status)) {
            finished = true
            onFinish()
          }
        })
      } catch {
        if (!controller.signal.aborted) setError(new Error('Assistant stream disconnected. Reconnecting…'))
      }
      if (!finished && !controller.signal.aborted) reconnect = setTimeout(connect, 1000)
    }
    connect()
    return () => { controller.abort(); clearTimeout(reconnect) }
  }, [id, onFinish])
  return { snapshot: snapshot?.id === id ? snapshot : null, error }
}
