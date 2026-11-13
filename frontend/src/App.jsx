import { useEffect, useState } from 'react'

const API = import.meta.env.VITE_API_URL || '/api'

async function request(path, token, options = {}) {
  const headers = {
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...options.headers,
  }
  if (options.body instanceof FormData) {
    delete headers['Content-Type']
  } else {
    headers['Content-Type'] ||= 'application/json'
  }
  const response = await fetch(`${API}${path}`, {
    ...options,
    headers,
  })
  if (response.status === 401 && token) window.dispatchEvent(new Event('auth:expired'))
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    const error = new Error(data.detail || 'Something went wrong. Please try again.')
    error.status = response.status
    throw error
  }
  return data
}

function App() {
  const [token, setToken] = useState(localStorage.getItem('upskill-token'))
  const [user, setUser] = useState(null)
  const [page, setPage] = useState('home')
  const [catalog, setCatalog] = useState({ roles: [], skills: [] })
  const [learningResources, setLearningResources] = useState([])
  const [profile, setProfile] = useState({ weekly_hours: 5, skills: [], courses: [], projects: [] })
  const [analysis, setAnalysis] = useState(null)
  const [roadmap, setRoadmap] = useState([])
  const [evidence, setEvidence] = useState([])
  const [reviews, setReviews] = useState([])
  const [studentProgress, setStudentProgress] = useState([])
  const [adminUsers, setAdminUsers] = useState([])
  const [alerts, setAlerts] = useState([])
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)

  async function loadSession(activeToken = token) {
    const [me, data, resources] = await Promise.all([request('/me', activeToken), request('/catalog', activeToken), request('/learning-resources', activeToken)])
    setUser(me); setCatalog(data); setLearningResources(resources)
    if (me.role === 'student') {
      const [p, alertData] = await Promise.all([
        request('/profile', activeToken),
        request('/alerts', activeToken),
      ])
      setProfile({ weekly_hours: p.weekly_hours, skills: p.skills, courses: p.courses || [], projects: p.projects || [], github_username: p.github_username || '', github_projects: p.github_projects || [] })
      setAlerts(alertData)
      if (me.target_role_id) {
        const [a, r, e] = await Promise.all([request('/analysis', activeToken), request('/roadmap', activeToken), request('/evidence/mine', activeToken)])
        setAnalysis(a); setRoadmap(r); setEvidence(e)
      } else {
        setAnalysis(null); setRoadmap([]); setEvidence([])
      }
    } else if (me.role === 'mentor' || me.role === 'admin') {
      const [reviewData, progressData] = await Promise.all([
        request('/mentor/reviews', activeToken),
        request('/mentor/progress', activeToken)
      ])
      setReviews(reviewData)
      setStudentProgress(progressData)
      if (me.role === 'admin') {
        const [adminRoles, users] = await Promise.all([request('/admin/roles', activeToken), request('/admin/users', activeToken)])
        setCatalog({ ...data, adminRoles })
        setAdminUsers(users)
      }
    }
  }

  useEffect(() => {
    function expireSession() {
      localStorage.removeItem('upskill-token')
      setToken(null)
      setUser(null)
      setMessage('Your session has expired. Please sign in again.')
    }
    window.addEventListener('auth:expired', expireSession)
    if (token) loadSession().catch((err) => setMessage(err.message))
    return () => window.removeEventListener('auth:expired', expireSession)
  }, [token])

  useEffect(() => {
    if (!token || user?.role !== 'student') return
    const pollAlerts = async () => {
      try {
        setAlerts(await request('/alerts', token))
      } catch (err) {
        if (err.status === 401) {
          localStorage.removeItem('upskill-token')
          setToken(null)
          setUser(null)
        }
      }
    }
    const timer = window.setInterval(pollAlerts, 60_000)
    return () => window.clearInterval(timer)
  }, [token, user?.role])

  async function act(fn, success = '') {
    setBusy(true); setMessage('')
    try { await fn(); if (success) setMessage(success) } catch (err) { setMessage(err.message) } finally { setBusy(false) }
  }

  async function authenticate(event) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const isRegister = form.get('mode') === 'register'
    await act(async () => {
      const result = await request(isRegister ? '/auth/register' : '/auth/login', null, { method: 'POST', body: JSON.stringify({ name: form.get('name'), email: form.get('email'), password: form.get('password') }) })
      localStorage.setItem('upskill-token', result.token); setToken(result.token); setUser(result.user)
    })
  }

  function signOut() { localStorage.removeItem('upskill-token'); setToken(null); setUser(null); setPage('home'); setMessage('') }

  async function saveProfile(event) {
    event.preventDefault()
    await act(async () => {
      const savedProfile = { ...profile, courses: profile.courses.filter(item => item.title.trim()), projects: profile.projects.filter(item => item.title.trim()) }
      await request('/profile', token, { method: 'PUT', body: JSON.stringify(savedProfile) })
      await loadSession()
      setPage('gaps')
    }, 'Your profile is saved.')
  }

  async function importGithub(username) {
    let result
    await act(async () => {
      result = await request('/profile/github', token, { method: 'PUT', body: JSON.stringify({ username }) })
      await loadSession()
    }, 'GitHub profile imported as skill evidence.')
    return result
  }

  async function disconnectGithub() {
    await act(async () => {
      await request('/profile/github', token, { method: 'DELETE' })
      await loadSession()
    }, 'GitHub disconnected and imported evidence removed.')
  }

  async function chooseRole(event) {
    const role_id = Number(event.target.value)
    if (!role_id) return
    await act(async () => {
      await request('/target', token, { method: 'PUT', body: JSON.stringify({ role_id }) })
      await loadSession()
      setPage('gaps')
    }, 'Your target role is saved.')
  }

  async function generateRoadmap() {
    await act(async () => {
      await request('/roadmap/generate', token, { method: 'POST' })
      await loadSession(); setPage('roadmap')
    }, 'Your roadmap is ready.')
  }

  async function progress(item, status, performance_score = 70) {
    await act(async () => {
      await request(`/roadmap/${item.id}`, token, { method: 'PATCH', body: JSON.stringify({ status, performance_score }) })
      if (status === 'completed') await request('/roadmap/generate', token, { method: 'POST' })
      await loadSession()
    }, status === 'completed' ? 'Progress saved. Your next recommendations have been adjusted.' : 'Progress updated.')
  }

  async function saveDeadline(item, localDateTime) {
    await act(async () => {
      const deadline = localDateTime ? new Date(localDateTime) : null
      if (deadline && Number.isNaN(deadline.getTime())) throw new Error('Choose a valid deadline.')
      await request(`/roadmap/${item.id}/deadline`, token, {
        method: 'PATCH',
        body: JSON.stringify({ due_at: deadline ? deadline.toISOString() : null }),
      })
      await loadSession()
    }, localDateTime ? 'Milestone deadline saved.' : 'Milestone deadline cleared.')
  }

  async function markAlertRead(alert) {
    await act(async () => {
      await request(`/alerts/${alert.id}/read`, token, { method: 'PATCH' })
      setAlerts(await request('/alerts', token))
    }, 'Alert marked as read.')
  }

  async function submitEvidence(event, item) {
    event.preventDefault(); const data = new FormData(event.currentTarget)
    await act(async () => {
      const url = String(data.get('url') || '').trim()
      const file = data.get('file')
      if (file instanceof File && file.size > 0) {
        if (file.size > 10 * 1024 * 1024) throw new Error('Evidence files must be 10 MB or smaller.')
        const body = new FormData()
        body.append('item_id', String(item.id))
        body.append('note', String(data.get('note') || ''))
        if (url) body.append('url', url)
        body.append('file', file)
        await request('/evidence/upload', token, { method: 'POST', body })
      } else if (url) {
        await request('/evidence', token, { method: 'POST', body: JSON.stringify({ item_id: item.id, url, note: data.get('note') }) })
      } else {
        throw new Error('Add a project URL or choose a file to submit.')
      }
      await loadSession(); setPage('roadmap')
    }, 'Evidence submitted for mentor review.')
  }

  async function downloadEvidence(evidence) {
    await act(async () => {
      const response = await fetch(`${API}${evidence.file_url}`, {
        headers: { Authorization: `Bearer ${token}` },
      })
      if (response.status === 401) window.dispatchEvent(new Event('auth:expired'))
      if (!response.ok) {
        const data = await response.json().catch(() => ({}))
        throw new Error(data.detail || 'Could not download this evidence file.')
      }
      const downloadUrl = URL.createObjectURL(await response.blob())
      const link = document.createElement('a')
      link.href = downloadUrl
      link.download = evidence.original_filename || 'completion-evidence'
      document.body.appendChild(link)
      link.click()
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(downloadUrl), 1000)
    }, 'Evidence download started.')
  }

  async function review(item, status, reviewerNote = '') {
    await act(async () => {
      const defaultNote = status === 'approved' ? 'Evidence reviewed.' : 'Please add evidence that demonstrates this milestone.'
      await request(`/mentor/reviews/${item.id}`, token, { method: 'PATCH', body: JSON.stringify({ status, reviewer_note: reviewerNote.trim() || defaultNote }) })
      await loadSession()
    }, 'Review saved.')
  }

  const done = roadmap.filter((x) => x.status === 'completed').length
  const completion = roadmap.length ? Math.round(done / roadmap.length * 100) : 0
  const unreadAlertCount = alerts.filter((alert) => !alert.read_at).length

  if (!token) return <AuthPage onSubmit={authenticate} message={message} busy={busy} />

  return <div className="shell">
    <aside className="sidebar">
      <a className="brand" href="#home" onClick={() => setPage('home')}><span className="brand-icon">p.</span><span>pathfinder<small>YOUR UPSKILLING COMPANION</small></span></a>
      <div className="side-label">YOUR SPACE</div>
      {user?.role === 'student' ? (
        <nav>
          <NavItem active={page === 'home'} onClick={() => setPage('home')} icon="O">Overview</NavItem>
          <NavItem active={page === 'profile'} onClick={() => setPage('profile')} icon="S">My skills</NavItem>
          <NavItem active={page === 'gaps'} onClick={() => setPage('gaps')} icon="G">Skill gaps</NavItem>
          <NavItem active={page === 'roadmap'} onClick={() => setPage('roadmap')} icon="M">My roadmap <span className="nav-count">{roadmap.length}</span></NavItem>
          <NavItem active={page === 'resources'} onClick={() => setPage('resources')} icon="R">Learning resources</NavItem>
          <NavItem active={page === 'alerts'} onClick={() => setPage('alerts')} icon="!">Alerts {unreadAlertCount > 0 && <span className="nav-count">{unreadAlertCount}</span>}</NavItem>
        </nav>
      ) : (
        <nav>
          <NavItem active={page === 'home'} onClick={() => setPage('home')} icon="?">Overview</NavItem>
          <NavItem active={page === 'progress'} onClick={() => setPage('progress')} icon="P">Student progress</NavItem>
          <NavItem active={page === 'reviews'} onClick={() => setPage('reviews')} icon="E">Evidence reviews <span className="nav-count">{reviews.length}</span></NavItem>
          {user?.role === 'admin' && <NavItem active={page === 'admin'} onClick={() => setPage('admin')} icon="A">Role catalog</NavItem>}
        </nav>
      )}
      <div className="sidebar-bottom"><div className="help-card"><div className="help-icon">✳</div><strong>Small steps add up.</strong><p>Keep learning at your own pace. Your path adapts as you do.</p></div><button className="profile-mini" onClick={signOut}><span className="avatar">{user?.name?.[0]?.toUpperCase()}</span><span><strong>{user?.name}</strong><small>{user?.role} · Sign out</small></span><span className="logout">↗</span></button></div>
    </aside>
    <main className="main"><header className="topbar"><span className="breadcrumb">Workspace <span>/</span> <strong>{pageTitle(page, user?.role)}</strong></span><div className="top-right"><span className="today">A little progress, every day</span><span className="avatar avatar-small">{user?.name?.[0]?.toUpperCase()}</span></div></header>
      <div className="content"><div className="welcome-row"><div><div className="eyebrow">{user?.role === 'student' ? 'YOUR LEARNING JOURNEY' : `${user?.role?.toUpperCase()} WORKSPACE`}</div><h1>{pageHeading(page, user?.name, user?.role)}</h1><p className="subheading">{pageSubtitle(page, user?.role)}</p></div>{message && <div className="toast" role="status">{message}</div>}</div>
        {user?.role === 'student' && page === 'home' && <StudentHome user={user} analysis={analysis} roadmap={roadmap} completion={completion} evidence={evidence} setPage={setPage} />}
        {user?.role === 'student' && page === 'profile' && <ProfilePage catalog={catalog} profile={profile} setProfile={setProfile} onSubmit={saveProfile} onGithubImport={importGithub} onGithubDisconnect={disconnectGithub} busy={busy} />}
        {user?.role === 'student' && page === 'gaps' && <GapPage catalog={catalog} analysis={analysis} onChoose={chooseRole} onGenerate={generateRoadmap} busy={busy} />}
        {user?.role === 'student' && page === 'roadmap' && <><RoadmapPage roadmap={roadmap} evidence={evidence} onProgress={progress} onEvidence={submitEvidence} onDownload={downloadEvidence} busy={busy} /><DeadlinePlanner roadmap={roadmap} onSave={saveDeadline} busy={busy} /></>}
        {user?.role === 'student' && page === 'alerts' && <AlertsPage alerts={alerts} onRead={markAlertRead} busy={busy} />}
        {(user?.role === 'mentor' || user?.role === 'admin') && page === 'progress' && <MentorProgressPage students={studentProgress} onReview={review} onDownload={downloadEvidence} busy={busy} onRefresh={() => act(() => loadSession(), 'Progress refreshed.')} />}
        {(user?.role === 'mentor' || user?.role === 'admin') && page === 'reviews' && <ReviewsPage reviews={reviews} onReview={review} onDownload={downloadEvidence} busy={busy} />}
        {user?.role === 'student' && page === 'resources' && <LearningResourcesPage resources={learningResources} skills={catalog.skills} />}
        {user?.role === 'admin' && page === 'admin' && <AdminPage catalog={catalog} users={adminUsers} currentUserId={user.id} token={token} reload={loadSession} act={act} />}
      </div>
    </main>
  </div>
}

function AuthPage({ onSubmit, message, busy }) {
  const [mode, setMode] = useState('register')
  return <main className="auth-layout"><div className="auth-story"><a className="brand brand-light" href="#"><span className="brand-icon">p.</span><span>pathfinder<small>YOUR UPSKILLING COMPANION</small></span></a><div className="story-copy"><div className="story-mark">✳</div><div className="eyebrow light-eyebrow">A CLEARER WAY FORWARD</div><h1>Your future<br />is a work<br /><em>in progress.</em></h1><p>Know where you are. See where you could go. Take the next small step.</p><div className="story-note"><span>✳</span> Made for the journey, not just the destination.</div></div><div className="story-footer">A personal learning space, built around you.</div></div><div className="auth-form-side"><div className="auth-form-wrap"><span className="eyebrow">YOUR NEXT CHAPTER STARTS HERE</span><h2>{mode === 'register' ? 'Let’s get to know you.' : 'Welcome back.'}</h2><p className="auth-caption">{mode === 'register' ? 'Create a free account and find your path forward.' : 'Sign in to pick up right where you left off.'}</p><form onSubmit={onSubmit} className="auth-form"><input type="hidden" name="mode" value={mode} />{mode === 'register' && <label>Your name<input name="name" placeholder="e.g. Samreen Khan" minLength="1" maxLength="100" required /></label>}<label>Email address<input name="email" type="email" placeholder="you@example.com" required /></label><label>Password<input name="password" type="password" placeholder="At least 8 characters" minLength={mode === 'register' ? 8 : 1} maxLength="72" required /></label>{message && <div className="form-error" role="alert">{message}</div>}<button className="button button-dark full-button" disabled={busy}>{busy ? 'One moment…' : mode === 'register' ? 'Create your account' : 'Sign in'} <span>→</span></button></form><p className="switch-auth">{mode === 'register' ? 'Already have an account?' : 'New to Pathfinder?'} <button onClick={() => setMode(mode === 'register' ? 'login' : 'register')}>{mode === 'register' ? 'Sign in' : 'Create an account'}</button></p><p className="auth-terms">Your skills are yours. Your progress is saved securely.</p></div></div></main>
}

function NavItem({ active, onClick, icon, children }) { return <button onClick={onClick} className={`nav-item ${active ? 'active' : ''}`}><span className="nav-icon">{icon}</span>{children}</button> }

function LearningResourcesPage({ resources, skills }) {
  const [skillId, setSkillId] = useState('')
  const [resourceType, setResourceType] = useState('')
  const filtered = resources.filter(item => (!skillId || String(item.skill_id) === skillId) && (!resourceType || item.resource_type === resourceType))
  return <><div className="panel resource-catalog-intro"><div className="eyebrow">CURATED LEARNING LIBRARY</div><h2>Find a resource for your next step.</h2><p>Browse courses, tutorials, videos, and certifications selected for the skills in your learning paths.</p><div className="resource-filters"><label>Skill<select value={skillId} onChange={e => setSkillId(e.target.value)}><option value="">All skills</option>{skills.map(skill => <option key={skill.id} value={skill.id}>{skill.name}</option>)}</select></label><label>Type<select value={resourceType} onChange={e => setResourceType(e.target.value)}><option value="">All types</option>{['Course','Tutorial','Video','Certification'].map(type => <option key={type}>{type}</option>)}</select></label></div></div>{filtered.length ? <div className="learning-resource-grid">{filtered.map(item => <article className="panel learning-resource-card" key={item.id}><div className="resource-card-tags"><span>{item.skill}</span><span>{item.resource_type}</span><span>{item.difficulty}</span></div><h3>{item.title}</h3><p>{item.description}</p><a className="button button-outline" href={item.url} target="_blank" rel="noreferrer">Open resource ↗</a></article>)}</div> : <div className="empty-state"><h3>No matching resources yet.</h3><p>Try another skill or type filter.</p></div>}</>
}

function StudentHome({ user, analysis, roadmap, completion, evidence, setPage }) {
  const next = roadmap.find((x) => x.status !== 'completed')
  return <><div className="hero-card"><div className="hero-copy"><span className="pill"><i></i> YOUR PATH, AT YOUR PACE</span><h2>{analysis ? <>Building toward <em>{analysis.role.name}</em></> : <>Let’s find a path<br />that feels <em>like yours.</em></>}</h2><p>{analysis ? analysis.role.description : 'Tell us what you know and what you’re curious about. We’ll help you map the next steps.'}</p><button className="button button-dark" onClick={() => setPage(analysis ? 'roadmap' : 'profile')}>{analysis ? 'Continue your roadmap' : 'Build your skill profile'} <span>→</span></button></div><div className="hero-art"><div className="orb orb-back"></div><div className="orb orb-front"><span>✳</span></div><div className="orbit-dot"></div><div className="orbit-caption">YOUR NEXT<br />CHAPTER</div></div><div className="hero-stamp">✳<br /><small>ONE STEP<br />AT A TIME</small></div></div><div className="section-heading"><div><div className="eyebrow">YOUR MOMENTUM</div><h2>A little progress goes a long way.</h2></div><button className="text-link" onClick={() => setPage('roadmap')}>View roadmap <span>↗</span></button></div><div className="stats-grid"><StatCard label="Role match" value={analysis ? `${analysis.match_score}%` : '—'} icon="◎" detail={analysis ? `toward ${analysis.role.name}` : 'choose a target role'} tone="green" /><StatCard label="Steps completed" value={`${roadmap.filter(x => x.status === 'completed').length} / ${roadmap.length}`} icon="✓" detail="every milestone counts" tone="peach" /><StatCard label="Your progress" value={`${completion}%`} icon="↗" detail={completion >= 100 ? 'roadmap complete' : 'you’re building momentum'} tone="blue" /></div><div className="home-lower"><div className="panel next-panel"><div className="panel-top"><div><div className="eyebrow">UP NEXT</div><h3>{next ? next.title : analysis ? 'Your roadmap is ready to begin' : 'Your first step starts here'}</h3></div><span className="round-arrow">→</span></div><p>{next ? next.reason : analysis ? 'Generate your personalised roadmap to see the recommended learning milestones.' : 'Add your current skills to discover where you want to grow.'}</p><button className="text-link" onClick={() => setPage(analysis ? 'roadmap' : 'profile')}>{analysis ? 'Pick up where you left off' : 'Set up your profile'} →</button></div><div className="panel activity-panel"><div className="eyebrow">RECENT ACTIVITY</div><h3>You’re making it happen.</h3>{evidence.length ? evidence.slice(0, 3).map(e => <div className="activity-row" key={e.id}><span className={`status-dot ${e.status}`}></span><span>{e.title}<small>{e.status === 'pending' ? 'Waiting for mentor review' : e.status}</small></span></div>) : <p>Your completed milestones and evidence will show up here.</p>}</div></div></>
}

function StatCard({ label, value, icon, detail, tone }) { return <div className="stat-card"><div className={`stat-icon ${tone}`}>{icon}</div><div className="stat-label">{label}</div><div className="stat-value">{value}</div><div className="stat-detail">{detail}</div></div> }

function ProfilePage({ catalog, profile, setProfile, onSubmit, onGithubImport, onGithubDisconnect, busy }) {
  const [githubUsername, setGithubUsername] = useState(profile.github_username || '')
  const [githubResult, setGithubResult] = useState(null)
  const current = Object.fromEntries(profile.skills.map(s => [s.skill_id, s.score]))
  function change(id, score) { setProfile(p => ({ ...p, skills: [...p.skills.filter(s => s.skill_id !== id), { skill_id: id, score: Number(score) }].sort((a, b) => a.skill_id - b.skill_id) })) }
  function edit(kind, index, field, value) { setProfile(p => ({ ...p, [kind]: p[kind].map((item, i) => i === index ? { ...item, [field]: field === 'skills' ? value.split(',').map(x => x.trim()).filter(Boolean) : value } : item) })) }
  function add(kind) { setProfile(p => ({ ...p, [kind]: [...p[kind], { title: '', details: '', skills: [], performance_score: null }] })) }
  function section(kind, heading, description, titleLabel) { return <section className="experience-section"><div className="experience-heading"><div><h3>{heading}</h3><p>{description}</p></div><button type="button" className="button button-outline" onClick={() => add(kind)}>+ Add</button></div>{profile[kind].map((item,i) => <div className="experience-row" key={`${kind}-${i}`}><label>{titleLabel}<input value={item.title} onChange={e=>edit(kind,i,'title',e.target.value)} placeholder={titleLabel} /></label><label>What did you learn or build?<textarea value={item.details} onChange={e=>edit(kind,i,'details',e.target.value)} rows="2" placeholder="A short note about your work" /></label><label>Related skills (comma separated)<input value={item.skills.join(', ')} onChange={e=>edit(kind,i,'skills',e.target.value)} placeholder="Python, SQL" /></label><label>Self rating<select value={item.performance_score ?? ''} onChange={e=>edit(kind,i,'performance_score',e.target.value === '' ? null : Number(e.target.value))}><option value="">Not rated</option>{[40,60,75,90,100].map(n=><option key={n} value={n}>{n}/100</option>)}</select></label><button type="button" className="experience-remove" onClick={()=>setProfile(p=>({...p,[kind]:p[kind].filter((_,j)=>j!==i)}))}>Remove</button></div>)}</section> }
  return <><section className="panel github-panel"><div><div className="eyebrow">OPTIONAL PROFILE IMPORT</div><h3>Bring in your GitHub projects.</h3><p>Import public repositories and programming languages as project evidence. Pathfinder only reads public GitHub data; no write access or token is requested. You can still add skills and projects manually below.</p></div><form className="github-form" onSubmit={async e=>{e.preventDefault();setGithubResult(null);const result=await onGithubImport(githubUsername);if(result)setGithubResult(result)}}><label className="field-label" htmlFor="github-username">GITHUB USERNAME<input id="github-username" autoComplete="off" value={githubUsername} onChange={e=>setGithubUsername(e.target.value)} placeholder="your-username" maxLength="39" /></label><button className="button button-dark" disabled={busy || !githubUsername.trim()}>{profile.github_username ? 'Refresh import' : 'Connect and import'}</button>{profile.github_username && <button type="button" className="button button-outline" disabled={busy} onClick={async()=>{await onGithubDisconnect();setGithubUsername('');setGithubResult(null)}}>Disconnect</button>}</form>{profile.github_username && <p className="github-connected">Connected to <strong>@{profile.github_username}</strong>. You can refresh with another username at any time.</p>}{githubResult && <p className="github-connected">Imported {githubResult.repositories_imported} repositories. Languages found: {githubResult.languages.join(', ') || 'none reported'}.</p>}{profile.github_projects?.length > 0 && <div className="github-projects"><strong>Imported projects and languages</strong><ul>{profile.github_projects.map(project=><li key={project.id}><a href={project.url} target="_blank" rel="noreferrer">{project.title}</a>{project.skills.length > 0 && <small>{project.skills.join(', ')}</small>}</li>)}</ul></div>}</section><form className="panel form-panel" onSubmit={onSubmit}><div className="form-intro"><div className="step-number">01</div><div><h3>Start with what you know.</h3><p>Rate your skills and add relevant courses and projects to personalize your learning plan.</p></div></div><label className="field-label">TIME YOU CAN SET ASIDE EACH WEEK <span>Helps us pace your plan</span><select value={profile.weekly_hours} onChange={e => setProfile(p => ({ ...p, weekly_hours: Number(e.target.value) }))}>{[1,2,3,5,7,10,15,20,30,40].map(n => <option key={n} value={n}>{n} hours per week</option>)}</select></label><div className="skill-list"><div className="list-head"><span>SKILL</span><span>YOUR PROFICIENCY</span><span>SCORE</span></div>{catalog.skills.map(skill => <div className="skill-row" key={skill.id}><span className="skill-name"><span className="skill-bullet">+</span>{skill.name}</span><input type="range" min="0" max="100" step="5" value={current[skill.id] ?? 0} onChange={e => change(skill.id,e.target.value)} aria-label={`${skill.name} proficiency`} /><select aria-label={`${skill.name} score`} value={current[skill.id] ?? 0} onChange={e => change(skill.id,e.target.value)}>{Array.from({length:21},(_,i)=>i*5).map(n=><option key={n} value={n}>{n}</option>)}</select></div>)}</div>{section('courses','Courses and classes','Include online courses, classes, or workshops you have taken.','Course or class name')}{section('projects','Projects','Include class, personal, or team projects.','Project name')}<div className="form-footer"><span>Stored with your account. If OpenAI is enabled on this server, profile details are sent to it for recommendations.</span><button className="button button-dark" disabled={busy}>Save my profile <span>?</span></button></div></form></>
}

function GapPage({ catalog, analysis, onChoose, onGenerate, busy }) {
  return <><div className="panel role-panel"><div className="role-icon">✳</div><div className="role-pick"><label className="field-label" htmlFor="role-select">A ROLE YOU’RE CURIOUS ABOUT</label><select id="role-select" value={analysis?.role.id || ''} onChange={onChoose}><option value="">Choose a career role…</option>{catalog.roles.map(r => <option value={r.id} key={r.id}>{r.name}</option>)}</select><p>Pick a direction. You can change it whenever your interests do.</p></div>{analysis && <div className="match-bubble"><strong>{analysis.match_score}%</strong><span>current match</span></div>}</div>{analysis ? <><div className="section-heading gap-heading"><div><div className="eyebrow">YOUR SKILL GAP REPORT</div><h2>Room to grow is room to go.</h2><p className="personalization-note">Personalized using {analysis.profile_summary?.courses || 0} courses, {analysis.profile_summary?.projects || 0} projects, skill gaps, and your progress ratings.</p></div><button className="button button-dark" onClick={onGenerate} disabled={busy}>Build my roadmap <span>→</span></button></div><div className="panel gaps-panel"><div className="gap-columns"><span>SKILL</span><span>YOUR LEVEL</span><span>ROLE NEEDS</span><span>GAP</span></div>{analysis.gaps.map((x, i) => <div className="gap-row" key={x.skill_id}><span className="gap-skill"><b>{String(i + 1).padStart(2, '0')}</b>{x.skill}<small>{x.course_count} courses | {x.project_count} projects</small></span><div className="level-cell"><i style={{ width: `${x.current}%` }}></i><span>{x.current}</span></div><div className="level-cell required"><i style={{ width: `${x.required}%` }}></i><span>{x.required}</span></div><span className={`gap-tag ${x.gap === 0 ? 'no-gap' : ''}`}>{x.gap ? `+${x.gap}` : 'On track'}</span></div>)}</div><p className="explain-note"><span>✳</span> Match score = your capped scores divided by the role’s total required scores. Priority combines skill gaps, relevant project experience, and performance ratings.</p></> : <div className="empty-state"><div className="empty-flower">✳</div><h3>Every path begins with a choice.</h3><p>Choose a role above to compare your current skills with what that role needs.</p></div>}</>
}

function RoadmapPage({ roadmap, evidence, onProgress, onEvidence, onDownload, busy }) {
  const [performance, setPerformance] = useState({})
  const done = roadmap.filter(x=>x.status==='completed').length
  return <><div className="roadmap-summary"><div><span className="eyebrow">YOUR PERSONAL LEARNING PLAN</span><h2>One milestone at a time.</h2><p>Prioritized for your skill gaps and profile. Rate completed steps to update your skill estimates and recommendations.</p><p className="personalization-note">Recommendation engine: {roadmap[0]?.recommendation_engine || 'Adaptive profile recommender'}.</p></div><div className="progress-ring" style={{'--progress':`${roadmap.length ? done/roadmap.length*100 : 0}%`}}><div><strong>{roadmap.length?Math.round(done/roadmap.length*100):0}%</strong><span>complete</span></div></div></div>{!roadmap.length ? <div className="empty-state"><div className="empty-flower">*</div><h3>Your next step is just around the corner.</h3><p>Choose a career role in Skill gaps, then build your personalised roadmap.</p></div> : <div className="roadmap-list">{roadmap.map((item,i)=><article className={`roadmap-card ${item.status==='completed'?'is-completed':''}`} key={item.id}><div className="roadmap-step"><span className="timeline-dot">{item.status==='completed'?'?':String(i+1).padStart(2,'0')}</span>{i<roadmap.length-1&&<span className="timeline-line"></span>}</div><div className="roadmap-body"><div className="roadmap-card-top"><div><span className="eyebrow">MILESTONE {String(i+1).padStart(2,'0')} {item.skill.toUpperCase()}</span><h3>{item.title}</h3></div><span className={`progress-tag ${item.status}`}>{item.status.replace('_',' ')}</span></div><div className="why-box"><span>*</span><p><strong>Why this resource</strong>{item.reason}</p></div><a className="resource-link" href={item.resource_url} target="_blank" rel="noreferrer"><span className="resource-icon">R</span><span>{item.resource_title || 'LEARNING RESOURCE'}<small>{item.resource_type ? item.resource_type + ' · ' + item.resource_difficulty : new URL(item.resource_url).hostname}</small></span><span className="external-arrow">&gt;</span></a><div className="project-box"><span className="project-icon">P</span><p><strong>Try it yourself</strong>{item.project}</p></div><a className="resource-link certification-link" href={item.certification_url} target="_blank" rel="noreferrer"><span className="resource-icon">C</span><span>OPTIONAL CERTIFICATION<small>{item.certification}</small></span><span className="external-arrow">&gt;</span></a><form className="evidence-form" onSubmit={e=>onEvidence(e,item)}><input name="url" type="url" placeholder="https:// link to your project or certificate" aria-label="Evidence link (optional)"/><label className="evidence-file-control">Upload a file (PDF, PNG, or JPEG; 10 MB max)<input name="file" type="file" accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg" aria-label="Upload evidence file (PDF, PNG, or JPEG, maximum 10 MB)"/></label><input name="note" placeholder="Add a note (optional)" aria-label="Evidence note"/><button className="button button-outline" disabled={busy}>Send for review</button></form>{evidence.filter(e=>e.item_id===item.id).map(e=><div className={`evidence-status ${e.status}`} key={e.id}><div>Evidence {e.status}{e.reviewer_note?` - ${e.reviewer_note}`:''}</div><EvidenceLinks evidence={e} onDownload={onDownload} busy={busy}/></div>)}<div className="card-actions"><label htmlFor={`progress-${item.id}`}>UPDATE PROGRESS</label><select id={`progress-${item.id}`} value={item.status} onChange={e=>onProgress(item,e.target.value,Number(performance[item.id] ?? 75))} disabled={busy}><option value="not_started">Not started</option><option value="in_progress">In progress</option><option value="completed">Completed</option></select><label htmlFor={`performance-${item.id}`}>HOW DID IT GO</label><select id={`performance-${item.id}`} value={performance[item.id] ?? 75} onChange={e=>setPerformance(p=>({...p,[item.id]:Number(e.target.value)}))} disabled={item.status==='completed'}><option value="40">Need more practice</option><option value="60">Getting there</option><option value="75">Comfortable</option><option value="90">Went well</option><option value="100">Could teach it</option></select></div></div></article>)}</div>}</>
}


function toLocalDateTimeInput(value) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return local.toISOString().slice(0, 16)
}

function DeadlinePlanner({ roadmap, onSave, busy }) {
  if (!roadmap.length) return null
  return (
    <section className="panel deadline-planner">
      <div className="eyebrow">PLAN YOUR TIME</div>
      <h3>Milestone deadlines</h3>
      <p>Set the date and time in your device’s local timezone. Pathfinder stores it in UTC.</p>
      <div className="deadline-list">
        {roadmap.map(item => <DeadlineRow key={item.id} item={item} onSave={onSave} busy={busy} />)}
      </div>
    </section>
  )
}

function DeadlineRow({ item, onSave, busy }) {
  const [value, setValue] = useState(() => toLocalDateTimeInput(item.due_at))
  useEffect(() => setValue(toLocalDateTimeInput(item.due_at)), [item.due_at])
  return (
    <form className="deadline-row" onSubmit={event => { event.preventDefault(); onSave(item, value) }}>
      <label>
        <span><strong>{item.title}</strong><small>{item.skill}</small></span>
        <input type="datetime-local" value={value} onChange={event => setValue(event.target.value)} />
      </label>
      <button className="button button-dark" disabled={busy}>Save</button>
      {item.due_at && <button type="button" className="button button-outline" disabled={busy} onClick={() => { setValue(''); onSave(item, '') }}>Clear</button>}
    </form>
  )
}

function AlertsPage({ alerts, onRead, busy }) {
  if (!alerts.length) {
    return <div className="empty-state"><div className="empty-flower">!</div><h3>You’re all caught up.</h3><p>Upcoming deadlines and roadmap milestones will appear here.</p></div>
  }
  const dateText = value => value ? new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value)) : ''
  return (
    <div className="alert-list">
      {alerts.map(alert => (
        <article className={`panel alert-card ${alert.read_at ? 'is-read' : ''}`} key={alert.id}>
          <div className="alert-card-top">
            <span className={`alert-kind ${alert.kind}`}>{alert.kind === 'deadline_soon' ? 'DUE SOON' : alert.kind === 'deadline_overdue' ? 'OVERDUE' : 'ROADMAP MILESTONE'}</span>
            {alert.deadline_at && <time dateTime={alert.deadline_at}>{dateText(alert.deadline_at)}</time>}
          </div>
          <h3>{alert.title}</h3>
          <p>{alert.message}</p>
          {!alert.read_at && <button className="button button-outline" onClick={() => onRead(alert)} disabled={busy}>Mark as read</button>}
        </article>
      ))}
    </div>
  )
}


function EvidenceLinks({ evidence, onDownload, busy }) {
  if (!evidence.url && !evidence.file_url) return null
  return <div className="evidence-attachments">
    {evidence.url && <a href={evidence.url} target="_blank" rel="noreferrer">Open submitted link</a>}
    {evidence.file_url && <button type="button" className="button button-outline" onClick={() => onDownload(evidence)} disabled={busy}>Download {evidence.original_filename || 'evidence file'}</button>}
  </div>
}

function MentorProgressPage({ students, onReview, onDownload, busy, onRefresh }) {
  const [reviewNotes, setReviewNotes] = useState({})
  if (!students.length) {
    return (
      <div className="empty-state">
        <div className="empty-flower">✳</div>
        <h3>No students to review yet.</h3>
        <p>Student accounts will appear here when they join Pathfinder.</p>
        <button className="button button-outline" onClick={onRefresh} disabled={busy}>Refresh</button>
      </div>
    )
  }

  return (
    <>
      <div className="section-heading">
        <div>
          <div className="eyebrow">MENTOR DASHBOARD</div>
          <h2>Learning at a glance.</h2>
        </div>
        <button className="button button-outline" onClick={onRefresh} disabled={busy}>
          {busy ? 'Refreshing…' : 'Refresh progress'}
        </button>
      </div>
      <div className="review-list">
      {students.map(student => (
        <article className="panel review-card" key={student.student_id}>
          <div className="eyebrow">STUDENT PROGRESS</div>

          <h3>{student.student_name}</h3>
          <p>{student.email}</p>

          <p>
            <strong>Target role:</strong>{' '}
            {student.target_role || 'Not selected'}
          </p>

          <div className="stats-grid">
            <StatCard
              label="Completed"
              value={student.completed_milestones}
              icon="✓"
              detail="milestones"
              tone="green"
            />

            <StatCard
              label="In progress"
              value={student.in_progress_milestones}
              icon="↗"
              detail="milestones"
              tone="peach"
            />

            <StatCard
              label="Not started"
              value={student.not_started_milestones}
              icon="○"
              detail="milestones"
              tone="blue"
            />
          </div>

          <div className="eyebrow">
            OVERALL COMPLETION
          </div>

          <h2>{student.completion_percentage}%</h2>

          <div className="progress-track">
            <div
              className="progress-fill"
              style={{
                width: `${student.completion_percentage}%`
              }}
            />
          </div>

          <p>
            {student.completed_milestones} of{' '}
            {student.total_milestones} milestones completed
          </p>

          <p>
            <strong>Pending evidence:</strong>{' '}
            {student.pending_evidence}
          </p>

          <div className="eyebrow">MILESTONES ({student.total_milestones})</div>
          {student.milestones.length ? (
            <div className="student-milestones">
              {student.milestones.map((milestone, index) => (
                <div className="student-milestone" key={milestone.id}>
                  <span className="student-milestone-number">{String(index + 1).padStart(2, '0')}</span>
                  <span className="student-milestone-title">
                    <strong>{milestone.title}</strong>
                    <small>{milestone.skill}</small>
                  </span>
                  <span className={`progress-tag ${milestone.status}`}>
                    {milestone.status.replace('_', ' ')}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <p>This student has not generated a roadmap yet.</p>
          )}

          {student.pending_reviews.length > 0 && (
            <div className="student-pending-reviews">
              <div className="eyebrow">EVIDENCE WAITING FOR YOUR REVIEW</div>
              {student.pending_reviews.map(evidence => (
                <div className="student-evidence" key={evidence.id}>
                  <div>
                    <strong>{evidence.title}</strong>
                    {evidence.note && <p>{evidence.note}</p>}
                    <EvidenceLinks evidence={evidence} onDownload={onDownload} busy={busy}/>
                    <textarea
                      value={reviewNotes[evidence.id] || ''}
                      onChange={event => setReviewNotes(notes => ({ ...notes, [evidence.id]: event.target.value }))}
                      placeholder="Feedback for the student (optional)"
                      aria-label={`Feedback for ${evidence.title}`}
                      rows="2"
                    />
                  </div>
                  <div className="review-actions">
                    <button className="button button-dark" onClick={() => onReview(evidence, 'approved', reviewNotes[evidence.id] || '')} disabled={busy}>Approve</button>
                    <button className="button button-outline" onClick={() => onReview(evidence, 'rejected', reviewNotes[evidence.id] || '')} disabled={busy}>Request changes</button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </article>
      ))}
      </div>
    </>
  )
}


function ReviewsPage({ reviews, onReview, onDownload, busy }) {
  const [reviewNotes, setReviewNotes] = useState({})
  if (!reviews.length) return <div className="empty-state"><div className="empty-flower">✓</div><h3>You’re all caught up.</h3><p>New student submissions will appear here.</p></div>
  return <div className="review-list">{reviews.map(e => <article className="panel review-card" key={e.id}><div className="eyebrow">PENDING EVIDENCE</div><h3>{e.title}</h3><p>Submitted by <strong>{e.student}</strong></p>{e.note && <p>{e.note}</p>}<EvidenceLinks evidence={e} onDownload={onDownload} busy={busy}/><label className="review-feedback">Feedback for the student<textarea value={reviewNotes[e.id] || ''} onChange={event => setReviewNotes(notes => ({ ...notes, [e.id]: event.target.value }))} rows="2" placeholder="Add a note (optional)" /></label><div className="review-actions"><button className="button button-dark" onClick={() => onReview(e, 'approved', reviewNotes[e.id] || '')} disabled={busy}>Approve ✓</button><button className="button button-outline" onClick={() => onReview(e, 'rejected', reviewNotes[e.id] || '')} disabled={busy}>Request changes ↻</button></div></article>)}</div>
}

function AdminPage({ catalog, users, currentUserId, token, reload, act }) {
  return <div className="admin-page">
    <div className="panel"><div className="eyebrow">USER ACCESS</div><h3>Manage accounts and roles</h3><p>Assign student, mentor, or admin access. Your own role is protected.</p>
      {users.map(account => <div className="admin-role" key={account.id}><strong>{account.name}</strong><span>{account.email}</span><select aria-label={`Role for ${account.email}`} value={account.role} disabled={account.id === currentUserId} onChange={e => act(async () => { await request(`/admin/users/${account.id}/role`, token, { method: 'PATCH', body: JSON.stringify({ role: e.target.value }) }); await reload() }, 'User role updated.')}><option value="student">Student</option><option value="mentor">Mentor</option><option value="admin">Admin</option></select></div>)}
    </div>
    <div className="panel"><div className="eyebrow">ROLE AND SKILL CATALOG</div><h3>Starter career paths</h3><p>The catalog supplies the role requirements used in each gap report. These scores are example values for this MVP.</p>{(catalog.adminRoles || []).map(r => <div className="admin-role" key={r.id}><strong>{r.name}</strong><span>{r.description}</span><small>{r.skills.map(s => `${s.name} ${s.required_score}`).join(', ')}</small></div>)}</div>
    <div className="panel admin-create"><div className="eyebrow">ADD A ROLE</div><h3>Grow the catalog.</h3><p>Add role skills as a JSON object, with each required proficiency score from 0 to 100.</p><form onSubmit={e => { e.preventDefault(); const d = new FormData(e.currentTarget); act(async () => { await request('/admin/roles', token, { method: 'POST', body: JSON.stringify({ name: d.get('name'), description: d.get('description'), skills: JSON.parse(d.get('skills')) }) }); await reload() }, 'Role added.') }}><label>Role name<input name="name" required minLength="2" placeholder="Product Designer" /></label><label>Description<input name="description" required placeholder="What this role does" /></label><label>Skill requirements<input name="skills" required defaultValue={'{"UX Research": 60, "Prototyping": 50}'} /></label><button className="button button-dark">Add role</button></form></div>
  </div>
}

function pageTitle(page, role) {
  if (role !== 'student') {
    if (page === 'admin') return 'Role catalog'
    if (page === 'reviews') return 'Evidence reviews'
    if (page === 'progress') return 'Student progress'
    return 'Overview'
  }
  return ({ home: 'Overview', profile: 'My skills', gaps: 'Skill gaps', roadmap: 'My roadmap', resources: 'Learning resources', alerts: 'Alerts' })[page] || 'Overview'
}
function pageHeading(page, name, role) {
  if (role !== 'student') {
    if (page === 'admin') return 'A growing catalogue.'
    if (page === 'reviews') return 'Progress worth recognising.'
    if (page === 'progress') return 'Every step tells a story.'
    return `Welcome back, ${name?.split(' ')[0] || 'there'}.`
  }
  return ({ home: `Welcome back, ${name?.split(' ')[0] || 'there'}.`, profile: 'A little about your skills.', gaps: 'See where you could grow.', roadmap: 'Your path is taking shape.', resources: 'A library for your learning.', alerts: 'Stay on top of your next steps.' })[page] || 'Welcome.'
}
function pageSubtitle(page, role) {
  if (role !== 'student') {
    if (page === 'admin') return 'Maintain accounts, roles, and requirements students use to plan.'
    if (page === 'reviews') return 'Review student evidence and leave a clear decision.'
    if (page === 'progress') return 'Track student milestones and learning progress.'
    return ''
  }
  return ({ home: 'Every journey is different. Yours starts right where you are.', profile: 'There is no perfect score. Just an honest place to begin.', gaps: 'A gap is not a setback. It is a direction.', roadmap: 'A thoughtful next step, picked just for you.', resources: 'Explore curated learning materials by skill and type.', alerts: 'Upcoming deadlines and progress milestones.' })[page] || ''
}

export default App
