import { reactive } from 'vue'

const KEY = 'daily-shop-auth'
const DEFAULTS = { token: '', role: '', loginName: '', userId: '', expiresAt: '' }

function load() {
  try {
    const raw = localStorage.getItem(KEY)
    if (!raw) return { ...DEFAULTS }
    const parsed = { ...DEFAULTS, ...JSON.parse(raw) }
    if (parsed.expiresAt && new Date(parsed.expiresAt).getTime() < Date.now()) {
      localStorage.removeItem(KEY)
      return { ...DEFAULTS }
    }
    return parsed
  } catch {
    return { ...DEFAULTS }
  }
}

export const auth = reactive(load())

export function setAuth(payload) {
  Object.assign(auth, payload)
  localStorage.setItem(KEY, JSON.stringify(auth))
}

export function clearAuth() {
  Object.assign(auth, DEFAULTS)
  localStorage.removeItem(KEY)
}

export function isLoggedIn() {
  return Boolean(auth.token)
}

export function homeForRole(role) {
  if (role === 'BUYER') return '/shop'
  if (role === 'CLERK') return '/staff/orders'
  if (role === 'OPS') return '/ops'
  return '/login'
}

export function roleLabel(role) {
  return { BUYER: '买家', CLERK: '店员', OPS: '运营' }[role] || role
}
