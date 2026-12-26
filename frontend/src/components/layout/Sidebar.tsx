import React from 'react'
import { NavLink } from 'react-router-dom'

const styles: Record<string, React.CSSProperties> = {
  sidebar: {
    width: '200px',
    minWidth: '200px',
    height: '100vh',
    background: '#1a1a2e',
    padding: '20px 0',
    display: 'flex',
    flexDirection: 'column',
    gap: '4px',
  },
  title: {
    color: '#e0e0e0',
    fontSize: '18px',
    fontWeight: 700,
    padding: '0 20px 20px',
    borderBottom: '1px solid #333',
    marginBottom: '12px',
  },
  link: {
    display: 'flex',
    alignItems: 'center',
    gap: '10px',
    padding: '10px 20px',
    color: '#aaa',
    textDecoration: 'none',
    fontSize: '14px',
    transition: 'all 0.2s',
  },
  activeLink: {
    background: '#16213e',
    color: '#fff',
    borderRight: '3px solid #0f3460',
  },
}

const links = [
  { to: '/', label: '对话', icon: '💬' },
  { to: '/import', label: '知识导入', icon: '📁' },
  { to: '/audio', label: '音频监听', icon: '🎙️' },
]

export function Sidebar() {
  return (
    <div style={styles.sidebar}>
      <div style={styles.title}>Interview Agent</div>
      {links.map((link) => (
        <NavLink
          key={link.to}
          to={link.to}
          style={({ isActive }) => ({
            ...styles.link,
            ...(isActive ? styles.activeLink : {}),
          })}
        >
          <span>{link.icon}</span>
          <span>{link.label}</span>
        </NavLink>
      ))}
    </div>
  )
}
