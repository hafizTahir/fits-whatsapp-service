/** Small fetch wrapper: JSON in and out, cookies included, errors carry the server's message. */
export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

export async function api<T = any>(path: string, opts: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, ...rest } = opts
  const r = await fetch(path, {
    credentials: 'same-origin',
    headers: { 'content-type': 'application/json', ...(rest.headers || {}) },
    ...rest,
    ...(json !== undefined ? { body: JSON.stringify(json), method: rest.method || 'POST' } : {}),
  })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) {
    const d = (data as any).detail
    throw new ApiError(r.status, typeof d === 'string' ? d : d?.message || `HTTP ${r.status}`)
  }
  return data as T
}
