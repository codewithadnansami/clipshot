import { useEffect, useRef, useState } from 'react'
import {
  Bell,
  Clapperboard,
  Download,
  LayoutDashboard,
  Library,
  Link,
  Plus,
  Settings,
  Sparkles,
  Upload,
  Video,
  WandSparkles,
} from 'lucide-react'
import './App.css'

const API = 'http://localhost:8000'

type Clip = {
  id: string
  title: string
  start: number
  end: number
  score: number
  status: string
  progress: number
  captions: Array<{ start: number; end: number; text: string }> | null
  edit_settings: Record<string, unknown> | null
  error: string | null
}

type Project = {
  id: string
  title: string
  source_url: string | null
  source_type: string
  source_status: string
  source_preview_available: boolean
  status: string
  stage: string
  progress: number
  duration: number | null
  width: number | null
  height: number | null
  transcript: Array<{ start: number; end: number; text: string }> | null
  error: string | null
  clips: Clip[]
}

type MusicItem = { id: string; name: string }
type SystemHealth = {
  ffmpeg: boolean
  ffprobe: boolean
  captions: boolean
  whisper: string
  whisper_model: string
  cuda: boolean
  ollama: boolean
  worker_online: boolean
}

async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, options)
  if (!response.ok) {
    const body = await response.json().catch(() => ({ detail: response.statusText }))
    throw new Error(body.detail || 'Request failed')
  }
  return response.json()
}

function formatTime(seconds: number) {
  const mins = Math.floor(seconds / 60)
  const secs = Math.floor(seconds % 60)
  return `${mins}:${secs.toString().padStart(2, '0')}`
}

function stageLabel(stage: string) {
  const labels: Record<string, string> = {
    queued: 'Waiting for the local worker',
    checking_video: 'Checking video metadata',
    extracting_audio: 'Extracting audio',
    transcribing: 'Transcribing speech with Whisper',
    selecting_highlights: 'Scoring transcript highlights',
    completed: 'Analysis complete',
    failed: 'Analysis failed',
  }
  return labels[stage] || ''
}

function youtubeVideoId(value: string) {
  try {
    const url = new URL(value.includes('://') ? value : `https://${value}`)
    const host = url.hostname.toLowerCase().replace(/^www\./, '')
    let id: string | null = null
    if (host === 'youtu.be') id = url.pathname.split('/').filter(Boolean)[0] || null
    if (['youtube.com', 'm.youtube.com', 'music.youtube.com'].includes(host)) {
      if (url.pathname === '/watch') id = url.searchParams.get('v')
      else {
        const parts = url.pathname.split('/').filter(Boolean)
        if (parts.length === 2 && ['embed', 'shorts', 'live'].includes(parts[0])) id = parts[1]
      }
    }
    return id && /^[A-Za-z0-9_-]{11}$/.test(id) ? id : null
  } catch {
    return null
  }
}

function isYoutubeHost(value: string) {
  try {
    const url = new URL(value.includes('://') ? value : `https://${value}`)
    return ['youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtu.be', 'www.youtu.be'].includes(url.hostname.toLowerCase())
  } catch {
    return false
  }
}

function App() {
  const [page, setPage] = useState('Dashboard')
  const [projects, setProjects] = useState<Project[]>([])
  const [selected, setSelected] = useState<Project | null>(null)
  const [selectedClip, setSelectedClip] = useState<Clip | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [sourceType, setSourceType] = useState<'upload' | 'direct' | 'youtube'>('upload')
  const [url, setUrl] = useState('')
  const [title, setTitle] = useState('')
  const [clipCount, setClipCount] = useState(5)
  const [clipDuration, setClipDuration] = useState(60)
  const [aspectRatio, setAspectRatio] = useState('9:16')
  const [captionStyle, setCaptionStyle] = useState('bold')
  const [manualStart, setManualStart] = useState(0)
  const [manualEnd, setManualEnd] = useState(30)
  const [zoom, setZoom] = useState(1.08)
  const fileRef = useRef<HTMLInputElement>(null)
  const authorizedFileRef = useRef<HTMLInputElement>(null)
  const [authorizedUpload, setAuthorizedUpload] = useState(false)
  const [musicLibrary, setMusicLibrary] = useState<MusicItem[]>([])
  const [systemHealth, setSystemHealth] = useState<SystemHealth | null>(null)
  const musicFileRef = useRef<HTMLInputElement>(null)

  async function refresh() {
    try {
      setProjects(await api<Project[]>('/api/projects'))
    } catch (err) {
      setError((err as Error).message)
    }
  }

  useEffect(() => {
    refresh()
  }, [])

  useEffect(() => {
    if (!selected || !['queued', 'processing', 'rendering'].includes(selected.status)) return
    const timer = window.setInterval(async () => {
      const updated = await api<Project>(`/api/projects/${selected.id}`)
      setSelected(updated)
      setProjects((current) => current.map((item) => item.id === updated.id ? updated : item))
    }, 1500)
    return () => window.clearInterval(timer)
  }, [selected?.id, selected?.status])

  useEffect(() => {
    if (!selectedClip || !['queued', 'rendering'].includes(selectedClip.status)) return
    const timer = window.setInterval(async () => {
      try {
        setSelectedClip(await api<Clip>(`/api/clips/${selectedClip.id}`))
      } catch (err) {
        setError((err as Error).message)
      }
    }, 1200)
    return () => window.clearInterval(timer)
  }, [selectedClip?.id, selectedClip?.status])

  useEffect(() => {
    if (page !== 'My Clips') return
    api<MusicItem[]>('/api/music').then(setMusicLibrary).catch((err) => setError((err as Error).message))
  }, [page])

  useEffect(() => {
    if (page !== 'Settings') return
    api<SystemHealth>('/api/system/status').then(setSystemHealth).catch((err) => setError((err as Error).message))
  }, [page])

  async function openProject(project: Project) {
    setSelected(await api<Project>(`/api/projects/${project.id}`))
    setPage('Create Clips')
  }

  async function uploadVideo(file: File) {
    setBusy(true)
    setError('')
    const form = new FormData()
    form.append('file', file)
    try {
      const project = await api<Project>(`/api/projects/upload?title=${encodeURIComponent(title || file.name.replace(/\.[^.]+$/, ''))}`, {
        method: 'POST',
        body: form,
      })
      await refresh()
      setSelected(project)
      setPage('Create Clips')
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function attachAuthorizedVideo(file: File) {
    if (!selected) return
    setBusy(true)
    setError('')
    const form = new FormData()
    form.append('file', file)
    form.append('authorized', String(authorizedUpload))
    try {
      const project = await api<Project>(`/api/projects/${selected.id}/source/upload`, { method: 'POST', body: form })
      await refresh()
      setSelected(project)
      setNotice('Authorized video uploaded. AI analysis and clip creation are now available.')
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function importUrl() {
    const normalizedUrl = url.trim()
    const youtubeId = youtubeVideoId(normalizedUrl)
    if (sourceType === 'youtube' && !youtubeId) {
      setError('Enter a valid YouTube video, Shorts, or youtu.be link.')
      return
    }
    setBusy(true)
    setError('')
    try {
      let project: Project
      if (isYoutubeHost(normalizedUrl)) {
        if (!youtubeId) throw new Error('Enter a valid YouTube video, Shorts, or youtu.be link.')
        project = await api<Project>('/api/projects', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title: title || 'YouTube project', source_url: normalizedUrl, source_type: 'youtube_link' }),
        })
      } else {
        project = await api<Project>('/api/projects/import', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title: title || 'Imported video', source_url: normalizedUrl, source_type: 'direct' }),
        })
      }
      await refresh()
      setSelected(project)
      setPage('Create Clips')
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function analyze(mode: 'automatic' | 'manual') {
    if (!selected) return
    setBusy(true)
    setError('')
    try {
      if (mode === 'automatic') {
        await api<{ accepted: boolean }>(`/api/projects/${selected.id}/analyze`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            clip_count: clipCount,
            max_duration: clipDuration,
            aspect_ratio: aspectRatio,
            caption_style: captionStyle,
          }),
        })
        setNotice('Real transcription and highlight analysis started')
        setSelected(await api<Project>(`/api/projects/${selected.id}`))
      } else {
        await api<Clip>(`/api/clips/manual?project_id=${selected.id}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title: title || 'Manual clip', start: manualStart, end: manualEnd }),
        })
        setSelected(await api<Project>(`/api/projects/${selected.id}`))
      }
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function renderClip(clip: Clip) {
    setBusy(true)
    setError('')
    try {
      const settings = {
        ...(clip.edit_settings || {}),
        zoom,
        music_id: clip.edit_settings?.music_id || null,
        music_volume: Number(clip.edit_settings?.music_volume ?? 0.12),
        width: aspectRatio === '9:16' ? 1080 : 1920,
        height: aspectRatio === '9:16' ? 1920 : 1080,
      }
      await api<Clip>(`/api/clips/${clip.id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: clip.title, start: clip.start, end: clip.end, edit_settings: settings }),
      })
      await api<{ accepted: boolean }>(`/api/clips/${clip.id}/render`, { method: 'POST' })
      setSelectedClip(await api<Clip>(`/api/clips/${clip.id}`))
      setNotice('FFmpeg export started')
      setSelected(await api<Project>(`/api/projects/${selected!.id}`))
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function saveClipSettings() {
    if (!selectedClip) return
    setBusy(true)
    try {
      const updated = await api<Clip>(`/api/clips/${selectedClip.id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: selectedClip.title,
          start: selectedClip.start,
          end: selectedClip.end,
          edit_settings: {
            ...(selectedClip.edit_settings || {}),
            zoom,
            music_id: selectedClip.edit_settings?.music_id || null,
            music_volume: Number(selectedClip.edit_settings?.music_volume ?? 0.12),
            width: aspectRatio === '9:16' ? 1080 : 1920,
            height: aspectRatio === '9:16' ? 1920 : 1080,
          },
        }),
      })
      setSelectedClip(updated)
      setNotice('Clip settings saved')
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function uploadMusic(file: File) {
    const form = new FormData()
    form.append('file', file)
    try {
      const item = await api<MusicItem>('/api/music/upload', { method: 'POST', body: form })
      setMusicLibrary((current) => [...current, item])
      if (selectedClip) {
        setSelectedClip({
          ...selectedClip,
          edit_settings: { ...(selectedClip.edit_settings || {}), music_id: item.id },
        })
      }
      setNotice('Background music uploaded')
    } catch (err) {
      setError((err as Error).message)
    }
  }

  const nav = [
    ['Dashboard', LayoutDashboard],
    ['Create Clips', WandSparkles],
    ['Projects', Library],
    ['My Clips', Clapperboard],
    ['Templates', Sparkles],
    ['Settings', Settings],
  ] as const

  const clipCountTotal = projects.reduce((sum, project) => sum + project.clips.length, 0)

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand"><div className="brand-mark"><Clapperboard size={18} /></div><span>Clipper</span></div>
        <nav>
          {nav.map(([label, Icon]) => (
            <button key={label} className={page === label ? 'nav-item active' : 'nav-item'} onClick={() => setPage(label)}>
              <Icon size={18} /><span>{label}</span>
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="worker-status"><span className="status-dot" />Local worker online</div>
        </div>
      </aside>

      <main>
        <header className="topbar">
          <div>
            <p className="eyebrow">Workspace</p>
            <h1>{page}</h1>
          </div>
          <div className="top-actions">
            <button className="icon-button" aria-label="Notifications"><Bell size={18} /></button>
            <button className="primary" onClick={() => setPage('Create Clips')}><Plus size={17} />New project</button>
          </div>
        </header>

        {(error || notice) && (
          <div className={error ? 'toast error' : 'toast'}>
            <span>{error || notice}</span>
            <button onClick={() => { setError(''); setNotice('') }}>×</button>
          </div>
        )}

        {page === 'Dashboard' && (
          <div className="page">
            <section className="welcome">
              <div><p className="eyebrow">Welcome back</p><h2>Turn long videos into<br />short-form clips</h2></div>
              <button className="primary large" onClick={() => setPage('Create Clips')}><Plus size={18} />Create new project</button>
            </section>

            <section className="stats">
              <div className="stat-card"><span>Total clips</span><strong>{clipCountTotal}</strong></div>
              <div className="stat-card"><span>Processing</span><strong>{projects.filter((p) => p.status === 'processing' || p.status === 'queued').length}</strong></div>
              <div className="stat-card"><span>Completed projects</span><strong>{projects.filter((p) => p.status === 'completed').length}</strong></div>
            </section>

            <section className="section">
              <div className="section-heading"><h3>Quick start</h3></div>
              <div className="quick-grid">
                <button onClick={() => { setSourceType('upload'); setPage('Create Clips') }}>
                  <div className="quick-icon"><Upload size={20} /></div><span><strong>Upload video</strong><small>MP4, MOV, MKV or WebM</small></span>
                </button>
                <button onClick={() => { setSourceType('direct'); setPage('Create Clips') }}>
                  <div className="quick-icon"><Link size={20} /></div><span><strong>Import direct URL</strong><small>Authorized direct video source</small></span>
                </button>
              </div>
            </section>

            <section className="section">
              <div className="section-heading"><h3>Recent projects</h3><button className="text-button" onClick={() => setPage('Projects')}>View all</button></div>
              {projects.length === 0 ? (
                <div className="empty-state"><Video size={28} /><p>No projects yet</p><button className="secondary" onClick={() => setPage('Create Clips')}>Create your first project</button></div>
              ) : (
                <div className="project-list">
                  {projects.slice(0, 5).map((project) => (
                    <button className="project-row" key={project.id} onClick={() => openProject(project)}>
                      <div className="project-thumb"><Video size={20} /></div>
                      <div><strong>{project.title}</strong><small>{project.duration ? formatTime(project.duration) : 'Awaiting metadata'} · {project.clips.length} clips</small></div>
                      <span className={`badge ${project.status}`}>{project.status}</span>
                    </button>
                  ))}
                </div>
              )}
            </section>
          </div>
        )}

        {page === 'Create Clips' && (
          <div className="page split-page">
            <section className="create-panel">
              {!selected ? (
                <>
                  <div className="source-tabs">
                    <button className={sourceType === 'upload' ? 'active' : ''} onClick={() => setSourceType('upload')}><Upload size={16} />Upload</button>
                    <button className={sourceType === 'direct' ? 'active' : ''} onClick={() => setSourceType('direct')}><Link size={16} />Direct URL</button>
                    <button className={sourceType === 'youtube' ? 'active' : ''} onClick={() => setSourceType('youtube')}><Link size={16} />YouTube</button>
                  </div>
                  {sourceType === 'upload' ? (
                    <button className="dropzone" onClick={() => fileRef.current?.click()}>
                      <input ref={fileRef} type="file" accept="video/mp4,video/quicktime,video/x-matroska,video/webm" onChange={(event) => event.target.files?.[0] && uploadVideo(event.target.files[0])} hidden />
                      <div className="upload-icon"><Upload size={24} /></div>
                      <strong>Drop a video or browse</strong>
                      <small>MP4, MOV, MKV or WebM · up to 5 GB</small>
                    </button>
                  ) : (
                    <div className="url-form">
                      <label>Video title<input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Untitled project" /></label>
                      <label>{sourceType === 'youtube' ? 'YouTube video link' : 'Authorized direct video URL'}<input value={url} onChange={(e) => setUrl(e.target.value)} placeholder={sourceType === 'youtube' ? 'https://youtu.be/…' : 'https://example.com/video.mp4'} /></label>
                      <small className="source-help">{sourceType === 'youtube' ? 'YouTube will play here using its official embed. To analyze or export, upload a video file you are authorized to process.' : 'Direct video links are downloaded for local processing. YouTube links can be added in the YouTube tab.'}</small>
                      <button className="primary" disabled={!url || busy} onClick={importUrl}>{sourceType === 'youtube' ? 'Add YouTube link' : 'Import video'}</button>
                    </div>
                  )}
                </>
              ) : (
                <div className="selected-source">
                  {selected.source_type === 'youtube_link' && selected.source_preview_available && selected.source_url && youtubeVideoId(selected.source_url) ? (
                    <div className="youtube-embed">
                      <iframe
                        src={`https://www.youtube-nocookie.com/embed/${youtubeVideoId(selected.source_url)}`}
                        title={selected.title}
                        allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                        referrerPolicy="strict-origin-when-cross-origin"
                        allowFullScreen
                      />
                    </div>
                  ) : (
                    <div className="source-preview"><Video size={32} /><span>{selected.source_type === 'youtube_link' ? 'Embedded preview unavailable' : selected.width && selected.height ? `${selected.width}×${selected.height}` : 'Source video'}</span></div>
                  )}
                  <div className="source-info"><p className="eyebrow">Selected source</p><h3>{selected.title}</h3><small>{selected.duration ? `${formatTime(selected.duration)} · ` : ''}{selected.source_type}</small></div>
                  {selected.source_type === 'youtube_link' && (
                    <div className="youtube-source-status">
                      <p className="source-status detected">YouTube link detected.</p>
                      <p className={`source-status ${selected.source_preview_available ? 'available' : 'unavailable'}`}>
                        {selected.source_preview_available ? 'Embedded preview available.' : 'Embedded preview unavailable for this video.'}
                      </p>
                      <p className="source-status unavailable">Processing source unavailable.</p>
                      <p className="source-status upload-required">Upload authorized video to continue.</p>
                      <p className="source-help">A link or embedded player does not provide the video file. Clipper will not download YouTube streams. Upload a file obtained through a method authorized for this video.</p>
                      <label className="authorization-check">
                        <input type="checkbox" checked={authorizedUpload} onChange={(event) => setAuthorizedUpload(event.target.checked)} />
                        I own this video or have explicit permission to upload and process it.
                      </label>
                      <input
                        ref={authorizedFileRef}
                        type="file"
                        accept="video/mp4,video/quicktime,video/x-matroska,video/webm,.mp4,.mov,.mkv,.webm"
                        hidden
                        onChange={(event) => event.target.files?.[0] && attachAuthorizedVideo(event.target.files[0])}
                      />
                      <button className="primary" disabled={!authorizedUpload || busy} onClick={() => authorizedFileRef.current?.click()}>
                        <Upload size={16} />Upload authorized video to continue
                      </button>
                    </div>
                  )}
                  {selected.error && <p className="inline-error">{selected.error}</p>}
                </div>
              )}
            </section>

            {selected && selected.source_type === 'youtube_link' && (
              <section className="settings-panel youtube-notice">
                <div className="youtube-notice-icon"><Link size={22} /></div>
                <h3>Processing source unavailable</h3>
                <p>The YouTube URL identifies the video and may provide an embedded preview. It does not make the video file available for transcription or rendering. Upload an authorized copy to continue.</p>
                {selected.source_url && <a className="secondary" href={selected.source_url} target="_blank" rel="noreferrer">Open on YouTube</a>}
              </section>
            )}

            {selected && selected.source_type !== 'youtube_link' && (
              <section className="settings-panel">
                <h3>Clip settings</h3>
                <div className="setting-grid">
                  <label>Number of clips<input type="number" min={1} max={30} value={clipCount} onChange={(e) => setClipCount(Number(e.target.value))} /></label>
                  <label>Max duration<select value={clipDuration} onChange={(e) => setClipDuration(Number(e.target.value))}><option value={30}>30 seconds</option><option value={60}>60 seconds</option><option value={90}>90 seconds</option></select></label>
                  <label>Aspect ratio<select value={aspectRatio} onChange={(e) => setAspectRatio(e.target.value)}><option>9:16</option><option>16:9</option></select></label>
                  <label>Caption style<select value={captionStyle} onChange={(e) => setCaptionStyle(e.target.value)}><option value="bold">Bold</option><option value="clean">Clean</option><option value="podcast">Podcast</option></select></label>
                </div>

                <div className="mode-actions">
                  <button className="primary" disabled={busy || selected.status === 'queued' || selected.status === 'processing'} onClick={() => analyze('automatic')}>
                    <WandSparkles size={17} />{selected.status === 'queued' || selected.status === 'processing' ? 'Analysis in progress' : 'Analyze with AI'}
                  </button>
                  <div className="manual-fields">
                    <label>Start<input type="number" min={0} step={0.1} value={manualStart} onChange={(e) => setManualStart(Number(e.target.value))} /></label>
                    <label>End<input type="number" min={0} step={0.1} value={manualEnd} onChange={(e) => setManualEnd(Number(e.target.value))} /></label>
                    <button className="secondary" disabled={busy} onClick={() => analyze('manual')}>Create manual clip</button>
                  </div>
                </div>

                {['queued', 'processing'].includes(selected.status) && (
                  <div className="analysis-progress">
                    <div className="progress"><span style={{ width: `${selected.progress}%` }} /></div>
                    <div className="analysis-stage">
                      <strong>{stageLabel(selected.stage) || 'Analysis in progress'} · {selected.progress}%</strong>
                      <small>{selected.stage === 'transcribing' ? 'Long videos can take several minutes on CPU. Transcript segments and progress update as Whisper processes them.' : 'The local worker processes one AI analysis at a time.'}</small>
                    </div>
                  </div>
                )}
                {selected.transcript && <div className="transcript"><h4>Timestamped transcript</h4><div>{selected.transcript.slice(0, 20).map((segment, index) => <p key={index}><span>{formatTime(segment.start)}</span>{segment.text}</p>)}</div></div>}

                {selected.clips.length > 0 && (
                  <div className="clip-results">
                    <h4>Generated clips</h4>
                    {selected.clips.map((clip) => (
                      <button className="clip-row" key={clip.id} onClick={() => { setSelectedClip(clip); setZoom(Number((clip.edit_settings?.zoom as number) || 1.08)); setAspectRatio(String(clip.edit_settings?.aspect_ratio || '9:16')); setPage('My Clips') }}>
                        <div><strong>{clip.title}</strong><small>{formatTime(clip.start)} — {formatTime(clip.end)} · score {clip.score}</small></div>
                        <span className={`badge ${clip.status}`}>{clip.status}</span>
                      </button>
                    ))}
                  </div>
                )}
              </section>
            )}
          </div>
        )}

        {(page === 'Projects' || page === 'My Clips') && (
          <div className="page">
            {page === 'My Clips' && selectedClip ? (
              <div className="editor-layout">
                <section className="preview-panel">
                  <div className="preview">
                    {selectedClip.status === 'ready' ? (
                      <video controls src={`${API}/api/clips/${selectedClip.id}/download`} />
                    ) : (
                      <div className="preview-placeholder"><Clapperboard size={38} /><span>{formatTime(selectedClip.start)} — {formatTime(selectedClip.end)}</span></div>
                    )}
                  </div>
                  <div className="timeline"><span style={{ left: '12%', width: '58%' }} /></div>
                </section>
                <aside className="editor-settings">
                  <h3>Clip editor</h3>
                  <span className={`badge ${selectedClip.status}`}>{selectedClip.status}{selectedClip.status === 'rendering' || selectedClip.status === 'queued' ? ` · ${selectedClip.progress}%` : ''}</span>
                  <label>Title<input value={selectedClip.title} onChange={(e) => setSelectedClip({ ...selectedClip, title: e.target.value })} /></label>
                  <label>Start <input type="number" step={0.1} value={selectedClip.start} onChange={(e) => setSelectedClip({ ...selectedClip, start: Number(e.target.value) })} /></label>
                  <label>End <input type="number" step={0.1} value={selectedClip.end} onChange={(e) => setSelectedClip({ ...selectedClip, end: Number(e.target.value) })} /></label>
                  <label>Aspect ratio<select value={aspectRatio} onChange={(e) => setAspectRatio(e.target.value)}><option>9:16</option><option>16:9</option></select></label>
                  <label>Zoom <input type="range" min={1} max={1.25} step={0.01} value={zoom} onChange={(e) => setZoom(Number(e.target.value))} /></label>
                  <label>Background music
                    <select
                      value={String(selectedClip.edit_settings?.music_id || '')}
                      onChange={(e) => setSelectedClip({
                        ...selectedClip,
                        edit_settings: {
                          ...(selectedClip.edit_settings || {}),
                          music_id: e.target.value || null,
                        },
                      })}
                    >
                      <option value="">No background music</option>
                      {musicLibrary.map((track) => <option key={track.id} value={track.id}>{track.name}</option>)}
                    </select>
                  </label>
                  <label>Music volume
                    <input
                      type="range"
                      min={0}
                      max={0.3}
                      step={0.01}
                      value={Number(selectedClip.edit_settings?.music_volume ?? 0.12)}
                      onChange={(e) => setSelectedClip({
                        ...selectedClip,
                        edit_settings: { ...(selectedClip.edit_settings || {}), music_volume: Number(e.target.value) },
                      })}
                    />
                  </label>
                  <input ref={musicFileRef} type="file" accept="audio/*" hidden onChange={(e) => e.target.files?.[0] && uploadMusic(e.target.files[0])} />
                  <button className="secondary" onClick={() => musicFileRef.current?.click()}><Upload size={15} />Upload custom music</button>
                  <div className="editor-actions">
                    <button className="secondary" disabled={busy} onClick={saveClipSettings}>Save settings</button>
                    <button className="primary" disabled={busy} onClick={() => renderClip(selectedClip)}><Download size={16} />Render & export</button>
                  </div>
                  {selectedClip.status === 'ready' && <a className="download-button" href={`${API}/api/clips/${selectedClip.id}/download`} download><Download size={16} />Download MP4</a>}
                  {selectedClip.error && <p className="inline-error">{selectedClip.error}</p>}
                </aside>
              </div>
            ) : (
              <>
                <div className="section-heading"><h3>{page}</h3></div>
                {projects.length === 0 ? (
                  <div className="empty-state"><Library size={28} /><p>{page === 'Projects' ? 'No saved projects' : 'No generated clips'}</p></div>
                ) : (
                  <div className="project-grid">
                    {projects.map((project) => (
                      <button className="project-card" key={project.id} onClick={() => openProject(project)}>
                        <div className="project-card-thumb"><Video size={28} /></div>
                        <strong>{project.title}</strong><small>{project.clips.length} clips · {project.status}</small>
                      </button>
                    ))}
                  </div>
                )}
              </>
            )}
          </div>
        )}

        {page === 'Templates' && (
          <div className="page">
            <div className="template-grid">
              {['Bold Center', 'Clean Minimal', 'Podcast'].map((template) => (
                <button className="template-card" key={template} onClick={() => { setCaptionStyle(template === 'Clean Minimal' ? 'clean' : template === 'Podcast' ? 'podcast' : 'bold'); setNotice(`${template} template selected`) }}>
                  <div className="template-preview"><span>THIS IS A CLIP</span></div><strong>{template}</strong>
                </button>
              ))}
            </div>
          </div>
        )}

        {page === 'Settings' && (
          <div className="page">
            <div className="settings-page">
              <h3>Local processing</h3>
              <p>The local worker must be running for transcription and rendering. This backend does not expose the host machine to the public internet.</p>
              <div className="system-grid">
                <span>FFmpeg</span><strong className={systemHealth?.ffmpeg ? 'ok' : 'bad'}>{systemHealth ? systemHealth.ffmpeg ? 'Available' : 'Missing' : 'Checking…'}</strong>
                <span>FFprobe</span><strong className={systemHealth?.ffprobe ? 'ok' : 'bad'}>{systemHealth ? systemHealth.ffprobe ? 'Available' : 'Missing' : 'Checking…'}</strong>
                <span>Caption filter</span><strong className={systemHealth?.captions ? 'ok' : 'bad'}>{systemHealth ? systemHealth.captions ? 'libass ready' : 'Requires FFmpeg with libass' : 'Checking…'}</strong>
                <span>Whisper</span><strong className={systemHealth?.whisper === 'installed' ? 'ok' : 'bad'}>{systemHealth ? `${systemHealth.whisper} · ${systemHealth.whisper_model}` : 'Checking…'}</strong>
                <span>GPU</span><strong>{systemHealth ? systemHealth.cuda ? 'CUDA available' : 'CPU fallback' : 'Checking…'}</strong>
                <span>Ollama</span><strong>{systemHealth ? systemHealth.ollama ? 'Available' : 'Optional / not installed' : 'Checking…'}</strong>
                <span>Worker</span><strong className={systemHealth?.worker_online ? 'ok' : 'bad'}>{systemHealth ? systemHealth.worker_online ? 'Online' : 'Offline' : 'Checking…'}</strong>
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  )
}

export default App
