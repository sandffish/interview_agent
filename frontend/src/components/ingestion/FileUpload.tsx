import React, { useState, useCallback } from 'react'
import { api } from '../../api/client'
import type { ImportResult, RAGItem, RAGStats } from '../../types'

const styles: Record<string, React.CSSProperties> = {
  container: { flex: 1, overflow: 'auto', padding: '20px 30px', background: '#f5f5f5' },
  card: { background: '#fff', borderRadius: '8px', padding: '20px', marginBottom: '16px', boxShadow: '0 1px 3px rgba(0,0,0,0.1)' },
  dropZone: { border: '2px dashed #ccc', borderRadius: '8px', padding: '40px', textAlign: 'center', cursor: 'pointer', transition: 'all 0.2s' },
  dropZoneActive: { borderColor: '#0f3460', background: '#e8f0fe' },
  button: { padding: '10px 20px', background: '#0f3460', color: '#fff', border: 'none', borderRadius: '6px', cursor: 'pointer', fontSize: '14px' },
  textArea: { width: '100%', minHeight: '100px', padding: '10px', border: '1px solid #ddd', borderRadius: '6px', fontSize: '13px', fontFamily: 'monospace', resize: 'vertical' },
  itemCard: { border: '1px solid #e0e0e0', borderRadius: '6px', padding: '12px', marginBottom: '8px' },
  tag: { display: 'inline-block', background: '#e8f0fe', color: '#0f3460', padding: '2px 8px', borderRadius: '4px', fontSize: '11px', marginRight: '4px' },
  stats: { display: 'flex', gap: '16px', flexWrap: 'wrap' },
  statBox: { background: '#f8f9fa', borderRadius: '6px', padding: '12px 16px', textAlign: 'center', minWidth: '100px' },
}

export function ImportPage() {
  const [dragActive, setDragActive] = useState(false)
  const [importResults, setImportResults] = useState<ImportResult[]>([])
  const [isImporting, setIsImporting] = useState(false)
  const [textMode, setTextMode] = useState('')
  const [ragItems, setRagItems] = useState<RAGItem[]>([])
  const [ragTotal, setRagTotal] = useState(0)
  const [stats, setStats] = useState<RAGStats | null>(null)
  const [searchKeyword, setSearchKeyword] = useState('')
  const [searchResults, setSearchResults] = useState<RAGItem[]>([])

  const loadStats = useCallback(async () => {
    const r = await api.getRAGStats()
    setStats(await r.json())
  }, [])

  const loadItems = useCallback(async () => {
    const r = await api.getRAGItems(1, 20)
    const data = await r.json()
    setRagItems(data.items || [])
    setRagTotal(data.total || 0)
  }, [])

  React.useEffect(() => {
    loadStats()
    loadItems()
  }, [loadStats, loadItems])

  const handleFile = async (file: File) => {
    setIsImporting(true)
    try {
      const r = await api.uploadFile(file)
      const result: ImportResult = await r.json()
      setImportResults(prev => [...prev, result])
      loadStats()
      loadItems()
    } catch (e) {
      setImportResults(prev => [...prev, { file_path: file.name, conversations_found: 0, summaries_stored: 0, errors: [String(e)], success: false }])
    } finally {
      setIsImporting(false)
    }
  }

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault()
    setDragActive(false)
    const files = Array.from(e.dataTransfer.files)
    files.forEach(handleFile)
  }

  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files || [])
    files.forEach(handleFile)
  }

  const handleImportText = async () => {
    if (!textMode.trim()) return
    setIsImporting(true)
    try {
      const r = await api.importText(textMode, 'direct_input.md')
      const result: ImportResult = await r.json()
      setImportResults(prev => [...prev, result])
      setTextMode('')
      loadStats()
      loadItems()
    } catch (e) {
      setImportResults(prev => [...prev, { file_path: 'text', conversations_found: 0, summaries_stored: 0, errors: [String(e)], success: false }])
    } finally {
      setIsImporting(false)
    }
  }

  const handleSearch = async () => {
    if (!searchKeyword.trim()) return
    const r = await api.searchRAG(searchKeyword)
    const data = await r.json()
    setSearchResults(data.items || [])
  }

  const handleDelete = async (id: string) => {
    await api.deleteRAGItem(id)
    loadStats()
    loadItems()
  }

  return (
    <div style={styles.container}>
      {/* Upload */}
      <div style={styles.card}>
        <h3 style={{ marginBottom: '12px' }}>导入对话文件</h3>
        <div
          style={{ ...styles.dropZone, ...(dragActive ? styles.dropZoneActive : {}) }}
          onDragOver={(e) => { e.preventDefault(); setDragActive(true) }}
          onDragLeave={() => setDragActive(false)}
          onDrop={handleDrop}
          onClick={() => document.getElementById('fileInput')?.click()}
        >
          <p style={{ fontSize: '24px', marginBottom: '8px' }}>📁</p>
          <p style={{ color: '#666' }}>拖拽文件到此处，或点击选择文件</p>
          <p style={{ color: '#999', fontSize: '12px', marginTop: '4px' }}>支持 .md / .txt 格式</p>
          <input id="fileInput" type="file" accept=".md,.txt" multiple style={{ display: 'none' }} onChange={handleFileSelect} />
        </div>
      </div>

      {/* Text import */}
      <div style={styles.card}>
        <h3 style={{ marginBottom: '12px' }}>直接输入对话文本</h3>
        <textarea
          style={styles.textArea}
          value={textMode}
          onChange={(e) => setTextMode(e.target.value)}
          placeholder={'格式示例:\n用户: 请介绍一下Redis缓存穿透。\nAI: 缓存穿透是指...\n\n用户: 那缓存击穿呢？\nAI: 缓存击穿是指...'}
        />
        <button style={{ ...styles.button, marginTop: '8px' }} onClick={handleImportText} disabled={isImporting || !textMode.trim()}>
          {isImporting ? '导入中...' : '开始导入'}
        </button>
      </div>

      {/* Import results */}
      {importResults.length > 0 && (
        <div style={styles.card}>
          <h3 style={{ marginBottom: '12px' }}>导入结果</h3>
          {importResults.map((r, i) => (
            <div key={i} style={{ ...styles.itemCard, borderColor: r.success ? '#4caf50' : '#f44336' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <strong>{r.file_path}</strong>
                <span style={{ color: r.success ? '#4caf50' : '#f44336' }}>
                  {r.success ? '✅ 完成' : '❌ 失败'}
                </span>
              </div>
              <div style={{ fontSize: '13px', color: '#666', marginTop: '4px' }}>
                找到 {r.conversations_found} 段对话，存储 {r.summaries_stored} 条知识
              </div>
              {r.errors.length > 0 && (
                <div style={{ fontSize: '12px', color: '#f44336', marginTop: '4px' }}>
                  {r.errors.join('; ')}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Stats */}
      {stats && (
        <div style={styles.card}>
          <h3 style={{ marginBottom: '12px' }}>知识库统计</h3>
          <div style={styles.stats}>
            <div style={styles.statBox}>
              <div style={{ fontSize: '24px', fontWeight: 700 }}>{stats.total_chunks}</div>
              <div style={{ fontSize: '12px', color: '#666' }}>总条目</div>
            </div>
            {Object.entries(stats.by_type).map(([type, count]) => (
              <div key={type} style={styles.statBox}>
                <div style={{ fontSize: '24px', fontWeight: 700 }}>{count}</div>
                <div style={{ fontSize: '12px', color: '#666' }}>{type}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Search */}
      <div style={styles.card}>
        <h3 style={{ marginBottom: '12px' }}>搜索知识库</h3>
        <div style={{ display: 'flex', gap: '8px', marginBottom: '12px' }}>
          <input
            style={{ flex: 1, padding: '8px 12px', border: '1px solid #ddd', borderRadius: '6px' }}
            value={searchKeyword}
            onChange={(e) => setSearchKeyword(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleSearch()}
            placeholder="输入关键词搜索..."
          />
          <button style={styles.button} onClick={handleSearch}>搜索</button>
        </div>
        {searchResults.length > 0 && (
          <div>
            {searchResults.map(item => (
              <RAGItemCard key={item.id} item={item} onDelete={handleDelete} />
            ))}
          </div>
        )}
      </div>

      {/* List */}
      <div style={styles.card}>
        <h3 style={{ marginBottom: '12px' }}>知识库列表 ({ragTotal})</h3>
        {ragItems.map(item => (
          <RAGItemCard key={item.id} item={item} onDelete={handleDelete} />
        ))}
        {ragItems.length === 0 && <p style={{ color: '#999' }}>暂无数据</p>}
      </div>
    </div>
  )
}

function RAGItemCard({ item, onDelete }: { item: RAGItem; onDelete: (id: string) => void }) {
  const meta = item.metadata || {}
  return (
    <div style={styles.itemCard}>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '4px' }}>
        <span style={{ fontWeight: 600, fontSize: '13px' }}>
          {(meta.type as string) || 'unknown'} | {item.id.slice(0, 8)}
        </span>
        <button
          style={{ background: 'none', border: 'none', color: '#f44336', cursor: 'pointer', fontSize: '12px' }}
          onClick={() => onDelete(item.id)}
        >
          删除
        </button>
      </div>
      <div style={{ fontSize: '13px', color: '#333', lineHeight: '1.5' }}>
        {item.content.slice(0, 200)}
        {item.content.length > 200 && '...'}
      </div>
      {Array.isArray(meta.topics) && meta.topics.length > 0 && (
        <div style={{ marginTop: '4px' }}>
          {(meta.topics as string[]).map((t: string, i: number) => <span key={i} style={styles.tag}>{t}</span>)}
        </div>
      )}
    </div>
  )
}
