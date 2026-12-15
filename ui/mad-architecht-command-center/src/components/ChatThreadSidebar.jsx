import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef, useState } from 'react'
import { MessageSquare, MoreHorizontal, Trash2, Pencil, Check, X } from 'lucide-react'
import { api } from '../api/client'
import useDismissable from '../lib/useDismissable'
import './workspace-chrome.css'

function formatRelativeTime(iso) {
  if (!iso) return ''
  const diff = Date.now() - new Date(iso).getTime()
  const m = Math.floor(diff / 60000)
  if (m < 1) return 'just now'
  if (m < 60) return `${m}m ago`
  const h = Math.floor(m / 60)
  if (h < 24) return `${h}h ago`
  return `${Math.floor(h / 24)}d ago`
}

const ChatThreadSidebar = forwardRef(function ChatThreadSidebar({ activeThreadId, onSelectThread, onDeleteThread, scopeUserId, disabled = false, selectionError = '', onRetrySelection, status = '' }, ref) {
  const [threads, setThreads] = useState([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [mutationError, setMutationError] = useState('')
  const [editingId, setEditingId] = useState(null)
  const [editTitle, setEditTitle] = useState('')
  const [actionsId, setActionsId] = useState(null)
  const [pending, setPending] = useState(false)
  const editRef = useRef(null)
  const listRef = useRef(null)
  const generation = useRef(0)
  const loadSequence = useRef(0)
  const returnFocus = useRef(null)
  const actionRowRef = useRef(null)
  const actionTriggerRef = useRef(null)
  const closeActions = useCallback(() => setActionsId(null), [])
  useDismissable(Boolean(actionsId) && !editingId && !pending, actionRowRef, closeActions, actionTriggerRef)

  const focusActions = threadId => {
    listRef.current?.querySelector(`[data-thread-id="${CSS.escape(threadId)}"] .chat-thread-more`)?.focus()
  }

  const loadThreads = async () => {
    const owner = generation.current
    const request = ++loadSequence.current
    setLoading(true)
    setLoadError('')
    try {
      const data = await api('/mammoth/chat/threads')
      if (!Array.isArray(data?.threads) || !data.threads.every(thread => thread && typeof thread.id === 'string'
        && thread.id && (thread.title == null || typeof thread.title === 'string'))) {
        throw new Error('Saved chats returned an invalid response. Please retry.')
      }
      if (owner !== generation.current || request !== loadSequence.current) return
      setThreads(data.threads)
    } catch (error) {
      if (owner === generation.current && request === loadSequence.current) {
        setLoadError(error instanceof Error ? error.message : 'Saved chats are temporarily unavailable.')
      }
    } finally {
      if (owner === generation.current && request === loadSequence.current) setLoading(false)
    }
  }

  useImperativeHandle(ref, () => ({ reload: loadThreads }))

  useEffect(() => {
    setThreads([])
    setEditingId(null)
    setActionsId(null)
    setMutationError('')
    setPending(false)
    loadThreads()
    return () => { generation.current += 1 }
  }, [scopeUserId])

  useEffect(() => {
    if (editingId) editRef.current?.focus()
    else if (!pending && returnFocus.current) {
      focusActions(returnFocus.current)
      returnFocus.current = null
    }
  }, [editingId, pending])

  const mutateThread = async (thread, deleting) => {
    const title = editTitle.trim()
    if (!deleting && !title) {
      setMutationError('Enter a name for this chat.')
      editRef.current?.focus()
      return
    }
    const owner = generation.current
    setPending(true)
    setMutationError('')
    try {
      const data = await api(`/mammoth/chat/threads/${encodeURIComponent(thread.id)}`, {
        method: deleting ? 'DELETE' : 'PATCH',
        ...(deleting ? {} : { body: { title } }),
      })
      if (deleting ? data?.deleted !== thread.id : data?.thread_id !== thread.id || typeof data?.title !== 'string') {
        throw new Error('Could not confirm the update. Reload saved chats before trying again.')
      }
      if (owner !== generation.current) return
      loadSequence.current += 1
      setLoading(false)
      setThreads(current => deleting ? current.filter(item => item.id !== thread.id)
        : current.map(item => item.id === thread.id ? { ...item, title: data.title } : item))
      setEditingId(null)
      setActionsId(null)
      if (deleting) onDeleteThread(thread.id)
      if (deleting) listRef.current?.focus()
      else returnFocus.current = thread.id
    } catch (error) {
      if (owner === generation.current) {
        setMutationError(error instanceof Error ? error.message : 'Could not update this chat. Please retry.')
      }
    } finally {
      if (owner === generation.current) setPending(false)
    }
  }

  const cancelEdit = threadId => {
    setEditingId(null)
    setMutationError('')
    focusActions(threadId)
  }

  return (
    <div ref={listRef} className="chat-thread-list" tabIndex={-1} aria-label="Saved chat list" aria-busy={loading || pending || Boolean(status)}>
      {loading && <p className="chat-thread-notice" role="status">Loading saved chats...</p>}
      {status && <p className="chat-thread-notice" role="status">{status}</p>}
      {selectionError && <div className="chat-thread-notice" role="alert">
        <p>{selectionError}</p>
        <button type="button" className="chat-thread-action" disabled={disabled} onClick={onRetrySelection}>Retry opening chat</button>
      </div>}
      {loadError && <div className="chat-thread-notice" role="alert">
        <p>{loadError}</p>
        <button type="button" className="chat-thread-action" onClick={loadThreads}>Retry saved chats</button>
      </div>}
      {mutationError && <div className="chat-thread-notice" role="alert">
        <p>{mutationError}</p>
        <button type="button" className="chat-thread-action" disabled={pending} onClick={() => {
          setMutationError(''); setEditingId(null); setActionsId(null); loadThreads()
        }}>Reload saved chats</button>
      </div>}
      {!loading && !loadError && threads.length === 0 && <p className="chat-thread-notice">No saved chats yet. Use New Chat to begin.</p>}
      {threads.map(thread => {
        const title = thread.title || 'Conversation'
        const active = thread.id === activeThreadId
        return (
          <div key={thread.id} ref={actionsId === thread.id ? actionRowRef : undefined}
            data-thread-id={thread.id} data-active={active} className="chat-thread-row"
            onKeyDown={event => {
              if (event.key !== 'Escape' || pending) return
              if (editingId === thread.id || actionsId === thread.id) {
                event.preventDefault()
                event.stopPropagation()
                if (editingId === thread.id) cancelEdit(thread.id)
                else { closeActions(); focusActions(thread.id) }
              }
            }}>
            <div className="chat-thread-line">
              <button type="button" className="chat-thread-select" disabled={disabled || pending}
                aria-label={`Open chat: ${title}`} aria-current={active ? 'true' : undefined}
                title={title}
                onClick={() => onSelectThread(thread.id)}>
                <MessageSquare size={14} style={{ flexShrink: 0 }} />
                <span style={{ minWidth: 0 }}>
                  <span className="chat-thread-title">{title}</span>
                  <span className="chat-thread-time">{[formatRelativeTime(thread.updated_at), thread.message_count > 0 ? `${thread.message_count} message${thread.message_count === 1 ? '' : 's'}` : ''].filter(Boolean).join(' | ')}</span>
                </span>
              </button>
              <button ref={actionsId === thread.id ? actionTriggerRef : undefined} type="button" className="chat-thread-action chat-thread-more" title="Chat options" aria-label={`Options for chat: ${title}`}
                disabled={disabled || pending} aria-expanded={actionsId === thread.id}
                onClick={() => { setActionsId(actionsId === thread.id ? null : thread.id); setMutationError(''); setEditingId(null) }}>
                <MoreHorizontal size={16} />
              </button>
            </div>
            {editingId === thread.id ? (
              <div className="chat-thread-edit">
                <input ref={editRef} aria-label="Chat name" maxLength={120} value={editTitle} disabled={pending || disabled}
                  onChange={event => setEditTitle(event.target.value)}
                  onKeyDown={event => {
                    if (event.key === 'Enter' && !pending && !disabled) mutateThread(thread, false)
                  }} />
                <button type="button" className="chat-thread-action" aria-label="Save chat name" disabled={pending || disabled} onClick={() => mutateThread(thread, false)}><Check size={16} /></button>
                <button type="button" className="chat-thread-action" aria-label="Cancel rename" disabled={pending} onClick={() => cancelEdit(thread.id)}><X size={16} /></button>
              </div>
            ) : actionsId === thread.id && (
              <div className="chat-thread-actions">
                <button type="button" className="chat-thread-action" aria-label={`Rename chat: ${title}`} disabled={disabled || pending}
                  onClick={() => { setEditingId(thread.id); setEditTitle(title); setMutationError('') }}><Pencil size={14} /> Rename</button>
                <button type="button" className="chat-thread-action" aria-label={`Delete chat: ${title}`} disabled={disabled || pending}
                  onClick={() => mutateThread(thread, true)}><Trash2 size={14} /> Delete</button>
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
})

export default ChatThreadSidebar
