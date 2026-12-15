import { useCallback, useEffect, useRef, useState } from 'react'
import { Bell, BellDot, CheckCheck, X, ExternalLink } from 'lucide-react'
import { api } from '../api/client'
import { useAuth } from '../lib/authContext'
import useDismissable from '../lib/useDismissable'
import './workspace-chrome.css'

const TYPE_COLORS = {
  system: 'var(--photon)',
  billing: '#f59e0b',
  agent: 'var(--mm-color-system-default)',
  security: '#f87171',
  info: 'var(--txt-sec)',
  warning: '#f59e0b',
}

const TYPE_ICONS = {
  system: '⚙️',
  billing: '💳',
  agent: '🤖',
  security: '🔒',
  info: 'ℹ️',
  warning: '⚠️',
}

function timeAgo(isoString) {
  if (!isoString) return ''
  const diff = Date.now() - new Date(isoString).getTime()
  const mins = Math.floor(diff / 60000)
  if (mins < 1) return 'just now'
  if (mins < 60) return `${mins}m ago`
  const hours = Math.floor(mins / 60)
  if (hours < 24) return `${hours}h ago`
  return `${Math.floor(hours / 24)}d ago`
}

export default function NotificationsDropdown() {
  const { user, loading } = useAuth()
  return loading ? null : <NotificationInbox key={user?.id || 'local'} />
}

function NotificationInbox() {
  const [open, setOpen] = useState(false)
  const [notifications, setNotifications] = useState([])
  const [unreadCount, setUnreadCount] = useState(null)
  const [loading, setLoading] = useState(false)
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState('')
  const [countError, setCountError] = useState(false)
  const [updating, setUpdating] = useState(false)
  const [needsReload, setNeedsReload] = useState(false)
  const ref = useRef(null)
  const triggerRef = useRef(null)
  const inboxRef = useRef(null)
  const alive = useRef(false)
  const generation = useRef(0)
  const pendingUpdate = useRef(false)
  const blocked = loading || updating || needsReload || !loaded

  useEffect(() => {
    alive.current = true
    return () => { alive.current = false; generation.current++ }
  }, [])

  // Poll unread count every 60 seconds
  useEffect(() => {
    if (open) return
    let mounted = true
    let request = 0
    const poll = async () => {
      if (pendingUpdate.current) return
      const current = ++request
      try {
        const data = await api('/notifications/unread-count')
        if (data?.status !== 'ok' || !Number.isSafeInteger(data.unread_count) || data.unread_count < 0) {
          throw new Error('Invalid notification count.')
        }
        if (mounted && current === request) {
          setUnreadCount(data.unread_count)
          setCountError(false)
        }
      } catch {
        if (mounted && current === request) {
          setUnreadCount(null)
          setCountError(true)
        }
      }
    }
    poll()
    const interval = setInterval(poll, 60_000)
    return () => {
      mounted = false
      clearInterval(interval)
    }
  }, [open])

  const loadNotifications = useCallback(async () => {
    const request = ++generation.current
    setLoading(true)
    setError('')
    try {
      const data = await api('/notifications?limit=30')
      if (data?.status !== 'ok' || !Array.isArray(data.notifications)
        || !data.notifications.every(item => item && typeof item.id === 'string' && item.id.length > 0
          && typeof item.title === 'string' && (item.read === undefined || typeof item.read === 'boolean')
          && ['body', 'type', 'created_at', 'action_url'].every(key => item[key] == null || typeof item[key] === 'string'))
        || !Number.isSafeInteger(data.unread_count) || data.unread_count < 0) {
        throw new Error('Invalid notification list.')
      }
      if (!alive.current || request !== generation.current) return
      setNotifications(data.notifications)
      setUnreadCount(data.unread_count)
      setCountError(false)
      setLoaded(true)
      setNeedsReload(false)
    } catch {
      if (alive.current && request === generation.current) {
        setError('Could not load notifications. Reload to check the latest state.')
        setNeedsReload(true)
        setUnreadCount(null)
      }
    } finally {
      if (alive.current && request === generation.current) setLoading(false)
    }
  }, [])

  // Load full list when opened
  useEffect(() => {
    if (!open) return
    loadNotifications()
    return () => { generation.current++ }
  }, [open, loadNotifications])

  useDismissable(open, ref, setOpen, triggerRef)

  useEffect(() => {
    if (open) inboxRef.current?.focus()
  }, [open])

  const updateNotification = async (path, method) => {
    if (blocked || pendingUpdate.current) return
    pendingUpdate.current = true
    setUpdating(true)
    setError('')
    try {
      const data = await api(path, { method })
      if (data?.status !== 'ok') throw new Error('Notification update was not confirmed.')
      if (alive.current) await loadNotifications()
    } catch {
      if (alive.current) {
        generation.current++
        setLoading(false)
        setNeedsReload(true)
        setUnreadCount(null)
        setError('Could not confirm the notification update. Reload notifications before another change.')
      }
    } finally {
      pendingUpdate.current = false
      if (alive.current) setUpdating(false)
    }
  }

  const markRead = id => updateNotification(`/notifications/${encodeURIComponent(id)}/read`, 'PATCH')
  const dismiss = id => updateNotification(`/notifications/${encodeURIComponent(id)}`, 'DELETE')
  const markAllRead = () => updateNotification('/notifications/mark-all-read', 'POST')

  return (
    <div ref={ref} style={{ position: 'relative' }}>
      <button
        ref={triggerRef}
        onClick={() => setOpen((v) => !v)}
        title={countError ? 'Notifications: unread count unavailable' : 'Notifications'}
        aria-label="Notifications"
        aria-expanded={open}
        style={{
          position: 'relative',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          background: 'none',
          border: '1px solid var(--border)',
          borderRadius: 8,
          color: 'var(--txt-sec)',
          padding: '6px 8px',
          cursor: 'pointer',
          flexShrink: 0,
        }}
      >
        {unreadCount > 0 ? <BellDot size={16} color="var(--photon)" /> : <Bell size={16} />}
        {(unreadCount > 0 || countError) && (
          <span
            style={{
              position: 'absolute',
              top: -5,
              right: -5,
              background: 'var(--mm-color-action-primary)',
              color: '#000',
              fontSize: '0.6rem',
              fontWeight: 800,
              borderRadius: 999,
              minWidth: 16,
              height: 16,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              padding: '0 3px',
            }}
          >
            {countError ? '!' : unreadCount > 99 ? '99+' : unreadCount}
          </span>
        )}
      </button>

      {open && (
        <div
          ref={inboxRef}
          tabIndex={-1}
          className="workspace-header-popover notification-inbox"
          role="region"
          aria-label="Notification inbox"
          style={{
            background: 'var(--card)',
            border: '1px solid var(--border)',
            borderRadius: 12,
            boxShadow: '0 8px 32px rgba(0,0,0,0.5)',
            zIndex: 9999,
            overflow: 'hidden',
          }}
        >
          {/* Header */}
          <div
            className="notification-inbox-header"
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              flexWrap: 'wrap',
              gap: 8,
              padding: '12px 14px 10px',
              borderBottom: '1px solid var(--border)',
            }}
          >
            <span style={{ fontWeight: 700, fontSize: '0.82rem', color: 'var(--txt-pri)' }}>
              Notifications{unreadCount > 0 && <span style={{ color: 'var(--photon)', marginLeft: 6 }}>({unreadCount} new)</span>}
            </span>
            <button type="button" onClick={loadNotifications} disabled={loading || updating} title="Reload notifications" aria-label="Reload notifications">
              Reload
            </button>
            {(unreadCount > 0 || notifications.some(n => !n.read)) && (
              <button
                onClick={markAllRead}
                disabled={blocked}
                title="Mark all read"
                aria-label="Mark all read"
                style={{
                  background: 'none',
                  border: 'none',
                  color: 'var(--txt-sec)',
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  gap: 4,
                  fontSize: '0.72rem',
                }}
              >
                <CheckCheck size={13} /> All read
              </button>
            )}
          </div>

          {/* List */}
          <div style={{ minHeight: 0, overflowY: 'auto' }}>
            {(error || countError) && (
              <p role="alert" style={{ padding: '0 14px', color: 'var(--txt-sec)', fontSize: '0.78rem' }}>
                {error || 'Unread count unavailable. Reload notifications to check.'}
              </p>
            )}
            {loading && (
              <div style={{ padding: '24px 0', textAlign: 'center', color: 'var(--txt-sec)', fontSize: '0.78rem' }}>
                Loading…
              </div>
            )}
            {!loading && loaded && !error && notifications.length === 0 && (
              <div style={{ padding: '32px 0', textAlign: 'center', color: 'var(--txt-sec)', fontSize: '0.78rem' }}>
                <Bell size={22} style={{ opacity: 0.4, marginBottom: 8, display: 'block', margin: '0 auto 8px' }} />
                You're all caught up
              </div>
            )}
            {!loading && notifications.map((n) => (
              <div
                key={n.id}
                onClick={() => !n.read && markRead(n.id)}
                style={{
                  display: 'flex',
                  gap: 10,
                  padding: '11px 14px',
                  borderBottom: '1px solid var(--border)',
                  background: n.read ? 'transparent' : 'rgba(0,149,255, 0.05)',
                  cursor: n.read || blocked ? 'default' : 'pointer',
                  transition: 'background 0.15s',
                }}
              >
                <span style={{ fontSize: '1rem', lineHeight: 1, flexShrink: 0, marginTop: 1 }}>
                  {TYPE_ICONS[n.type] || 'ℹ️'}
                </span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 6 }}>
                    <p
                      style={{
                        margin: 0,
                        fontSize: '0.78rem',
                        fontWeight: n.read ? 500 : 700,
                        color: n.read ? 'var(--txt-sec)' : 'var(--txt-pri)',
                        lineHeight: 1.35,
                      }}
                    >
                      {n.title}
                    </p>
                    <button
                      onClick={(e) => { e.stopPropagation(); dismiss(n.id) }}
                      disabled={blocked}
                      style={{ background: 'none', border: 'none', color: 'var(--txt-mut)', cursor: 'pointer', padding: 0, flexShrink: 0, lineHeight: 1 }}
                      title="Dismiss"
                    >
                      <X size={12} />
                    </button>
                  </div>
                  <p style={{ margin: '3px 0 4px', fontSize: '0.73rem', color: 'var(--txt-sec)', lineHeight: 1.45 }}>
                    {n.body}
                  </p>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    {!n.read && (
                      <button type="button" disabled={blocked} onClick={(event) => { event.stopPropagation(); markRead(n.id) }}>
                        Mark read
                      </button>
                    )}
                    <span
                      style={{
                        fontSize: '0.66rem',
                        color: TYPE_COLORS[n.type] || 'var(--txt-mut)',
                        fontWeight: 600,
                        textTransform: 'uppercase',
                        letterSpacing: '0.08em',
                      }}
                    >
                      {n.type}
                    </span>
                    <span style={{ fontSize: '0.66rem', color: 'var(--txt-mut)' }}>{timeAgo(n.created_at)}</span>
                    {n.action_url && (
                      <a
                        href={n.action_url}
                        style={{ marginLeft: 'auto', color: 'var(--photon)', fontSize: '0.68rem', display: 'flex', alignItems: 'center', gap: 2, textDecoration: 'none' }}
                        onClick={(e) => e.stopPropagation()}
                      >
                        View <ExternalLink size={10} />
                      </a>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
