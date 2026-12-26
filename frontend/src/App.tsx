import React from 'react'
import { BrowserRouter, Routes, Route } from 'react-router-dom'
import { Sidebar } from './components/layout/Sidebar'
import { ChatPage } from './pages/ChatPage'
import { ImportPage } from './pages/ImportPage'
import { AudioPage } from './pages/AudioPage'

const layoutStyle: React.CSSProperties = {
  display: 'flex',
  height: '100vh',
  overflow: 'hidden',
}

const contentStyle: React.CSSProperties = {
  flex: 1,
  display: 'flex',
  flexDirection: 'column',
  background: '#f5f5f5',
  overflow: 'hidden',
}

export default function App() {
  return (
    <BrowserRouter>
      <div style={layoutStyle}>
        <Sidebar />
        <div style={contentStyle}>
          <Routes>
            <Route path="/" element={<ChatPage />} />
            <Route path="/import" element={<ImportPage />} />
            <Route path="/audio" element={<AudioPage />} />
          </Routes>
        </div>
      </div>
    </BrowserRouter>
  )
}
