import { createContext, useContext, useState } from 'react'
import { createPortal } from 'react-dom'
import './workspace-chrome.css'

const HeaderActionsContext = createContext(undefined)

export default function WorkspaceChrome({ title, navigation, utilities, children }) {
  const [actionsHost, setActionsHost] = useState(null)

  return (
    <HeaderActionsContext.Provider value={actionsHost}>
      <header className="workspace-header" aria-label="Workspace header">
        <div className="workspace-header-context">
          {navigation}
          <span className="workspace-header-title">{title}</span>
        </div>
        <div className="workspace-header-actions" ref={setActionsHost} />
        <div className="workspace-header-utilities">{utilities}</div>
      </header>
      {children}
    </HeaderActionsContext.Provider>
  )
}

export function WorkspaceHeaderActions({ title, children }) {
  const host = useContext(HeaderActionsContext)
  const actions = <div className="workspace-page-actions">{children}</div>

  return (
    <>
      <h1 className="workspace-visually-hidden">{title}</h1>
      {host === undefined ? (
        <div className="workspace-standalone-header">
          <span className="workspace-header-title" aria-hidden="true">{title}</span>
          {actions}
        </div>
      ) : host ? createPortal(actions, host) : null}
    </>
  )
}
