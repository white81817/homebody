import {
  RouterProvider,
  createBrowserRouter,
  Routes,
  Route,
  Link,
  useParams,
  Navigate,
  useNavigate,
} from 'react-router-dom'
import { useState, useEffect, useRef } from 'react'
import { ArrowRight, Plus, Trash2, UploadCloud, FileImage, Layers, DraftingCompass } from 'lucide-react'
import { api, message, recent } from './lib/api'
import type { ConfigResponse, ProjectResponse } from './lib/plan/types.gen'
import sample from '../../backend/fixtures/sample_2r2l.png'
import Workspace from './Workspace'
import Illustration from './Illustration'
import './index.css'

function Brand() {
  return (
    <Link className="brand" to="/">
      <img src="/favicon.svg" width="32" />
      homebody
    </Link>
  )
}
function Landing({ create, config }: { create: boolean; config: ConfigResponse }) {
  const [projects, setProjects] = useState(recent)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const navigate = useNavigate()
  async function start(name: string, code = '', demo = false) {
    setBusy(true)
    try {
      const { id } = await api.create(name, code)
      navigate('/p/' + id + '/upload' + (demo ? '?sample=1' : ''))
    } catch (e) {
      setError(message(e))
      setBusy(false)
    }
  }
  return (
    <div className="home">
      <header>
        <Brand />
        <span className="provider">{config.provider === 'mock' ? '範例辨識模式' : '平面圖辨識'}</span>
      </header>
      {create ? (
        <section className="card">
          <small>01 / 02 建立專案</small>
          <h2>替空間取個名字</h2>
          <form
            onSubmit={(e) => {
              e.preventDefault()
              const data = new FormData(e.currentTarget)
              void start(String(data.get('name')).trim(), String(data.get('code') ?? ''))
            }}
          >
            <label>
              專案名稱
              <input
                name="name"
                autoFocus
                required
                pattern=".*\S.*"
                maxLength={100}
                placeholder="例如：新北・兩房一廳"
              />
            </label>
            {config.accessCodeRequired && (
              <label>
                邀請碼
                <input required name="code" type="password" />
              </label>
            )}
            <p>編輯權杖只存於這個瀏覽器。清除網站資料或更換瀏覽器將無法開啟專案。</p>
            <button className="primary" disabled={busy}>
              建立專案 <ArrowRight />
            </button>{' '}
            <Link to="/">返回首頁</Link>
          </form>
        </section>
      ) : (
        <>
          <section className="hero">
            <div>
              <small>
                <DraftingCompass /> 居家空間規劃
              </small>
              <h1>
                從一張平面圖，
                <br />
                走進你的家<span>。</span>
              </h1>
              <p>
                匯入建商平面圖或房屋掃描檔，校正尺寸、試擺家具，
                <br />
                再用 3D 漫遊與立面圖確認每個角落。
              </p>
              <div className="row">
                <Link className="primary" to="/new">
                  <Plus />
                  新增專案
                </Link>
                {config.provider === 'mock' && !config.accessCodeRequired && (
                  <button disabled={busy} onClick={() => start('兩房兩廳・範例', '', true)}>
                    體驗範例 <ArrowRight />
                  </button>
                )}
              </div>
            </div>
            <Illustration />
          </section>
          <section className="projects">
            <h3>
              <Layers /> 我的專案 <small>{projects.length}</small>
            </h3>
            {!projects.length && <p>在這個瀏覽器建立的專案會顯示在這裡。</p>}
            {projects.map((p) => (
              <div className="row" key={p.id}>
                <Link to={'/p/' + p.id + '/edit'}>
                  <FileImage />
                  {p.name}
                  <time>{new Date(Number(p.at)).toLocaleDateString('zh-TW')}</time>
                  <ArrowRight />
                </Link>
                <button
                  aria-label={'刪除' + p.name}
                  onClick={async () => {
                    if (confirm('永久刪除「' + p.name + '」及原圖？'))
                      try {
                        await api.remove(p.id)
                        setProjects(recent())
                      } catch (e) {
                        setError(message(e))
                      }
                  }}
                >
                  <Trash2 />
                </button>
              </div>
            ))}
          </section>
        </>
      )}
      {error && <p role="alert">{error}</p>}
    </div>
  )
}
function Upload({
  project,
  config,
  done,
}: {
  project: ProjectResponse
  config: ConfigResponse
  done: (data: ProjectResponse, dirty: boolean) => void
}) {
  const [progress, setProgress] = useState('')
  const [error, setError] = useState('')
  const [file, setFile] = useState<File>()
  const [hasImage, setImage] = useState(!!project.image)
  const controller = useRef<AbortController>()
  const picker = useRef<HTMLInputElement>(null)
  useEffect(() => () => controller.current?.abort(), [])
  const demo = new URLSearchParams(location.search).has('sample')
  const limit = config.limits.maxUploadBytes
  async function run(action: 'file' | 'retry' | 'sample') {
    const { id, version } = project
    const { signal } = (controller.current = new AbortController())
    setError('')
    try {
      setProgress('準備檔案中')
      if (action === 'file' && file) {
        if (file.size > limit) {
          setError('檔案超過大小限制。')
          return
        }
        if (/\.(json|usdz|glb|obj)$/i.test(file.name)) {
          setProgress('上傳並解析掃描檔中')
          const result = await api.scan(id, file, version, signal)
          done({ ...project, ...result }, false)
          return
        }
      }
      if (config.provider !== 'mock' || !config.extractionEnabled) {
        setError('目前僅開放模擬辨識，請使用掃描檔或啟用 mock。')
        return
      }
      if (action !== 'retry') {
        setProgress('上傳平面圖中')
        const blob = action === 'sample' ? await (await fetch(sample, { signal })).blob() : file!
        await api.upload(id, blob, signal)
        setImage(true)
      }
      setProgress('辨識牆面、門窗與空間中')
      const result = await api.extract(id, {}, signal)
      done({ ...project, ...result }, true)
    } catch (e) {
      setError(signal.aborted ? '已停止等待，請重新載入確認專案狀態。' : message(e))
    } finally {
      setProgress('')
    }
  }
  return (
    <div className="home">
      <header>
        <Brand />
      </header>
      <section className="card">
        <small>02 / 02 {project.name}</small>
        <h2>匯入空間資料</h2>
        <p>請裁切至單戶、單層、正向且牆面垂直相交的平面圖。檔案上限 {Math.floor(limit / 1048576)} MB。</p>
        <input
          hidden
          type="file"
          ref={picker}
          accept=".png,.jpg,.jpeg,.webp,.json,.usdz,.obj,.glb"
          onChange={(e) => setFile(e.target.files?.[0])}
        />
        <button
          className="drop"
          disabled={!!progress}
          onClick={() => picker.current?.click()}
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault()
            setFile(e.dataTransfer.files[0])
          }}
        >
          <UploadCloud />
          {file?.name ?? '拖曳檔案到這裡，或點選檔案'}
          <span>PNG、JPG、WebP / RoomPlan JSON、USDZ、GLB、OBJ</span>
        </button>
        <p>
          USDZ 需包含 RoomPlan JSON。GLB 和 OBJ
          僅提供概略牆線，需自行加入門窗。掃描原檔不保留，平面圖與專案資料會存於伺服器。
        </p>
        {config.provider === 'mock' && (
          <p>
            模擬辨識僅支援
            <a href={sample} download="sample_2r2l.png">
              範例平面圖
            </a>
            。掃描檔可直接匯入。
          </p>
        )}
        {progress ? (
          <div role="status">
            <progress /> {progress}… <button onClick={() => controller.current?.abort()}>取消</button>
          </div>
        ) : (
          <div className="row">
            <button className={demo && !file ? '' : 'primary'} disabled={!file} onClick={() => run('file')}>
              匯入檔案
            </button>
            {config.provider === 'mock' && (
              <button className={demo && !file ? 'primary' : ''} onClick={() => run('sample')}>
                使用範例平面圖
              </button>
            )}
            {hasImage && <button onClick={() => run('retry')}>重新辨識</button>}
          </div>
        )}
        {error && (
          <p role="alert">
            {error} <button onClick={() => location.reload()}>重新載入</button>
          </p>
        )}
      </section>
    </div>
  )
}
function Project({ config }: { config: ConfigResponse }) {
  const { id } = useParams()
  return <ProjectSession key={id} config={config} />
}
function ProjectSession({ config }: { config: ConfigResponse }) {
  const { id = '', view } = useParams()
  const [loaded, setLoaded] = useState<{ project: ProjectResponse; dirty: boolean }>()
  const [error, setError] = useState('')
  const navigate = useNavigate()
  useEffect(() => {
    let live = true
    api
      .project(id)
      .then((project) => {
        if (live) setLoaded({ project, dirty: false })
      })
      .catch((e) => setError(message(e)))
    return () => {
      live = false
    }
  }, [id])
  if (!loaded)
    return (
      <div className="card">
        <Brand />
        <p>{error || '讀取專案中…'}</p>
      </div>
    )
  const { project, dirty } = loaded
  if (!project.plan.source && !project.plan.scan && !project.plan.walls?.length)
    return (
      <Upload
        config={config}
        project={project}
        done={(project, dirty) => {
          setLoaded({ project, dirty })
          navigate('/p/' + id + '/edit', { replace: true })
        }}
      />
    )
  if (!['edit', '3d', 'elevations'].includes(view ?? '')) return <Navigate replace to={'/p/' + id + '/edit'} />
  return <Workspace initial={project} dirty={dirty} view={view!} />
}
function App() {
  const [config, setConfig] = useState<ConfigResponse>()
  const [error, setError] = useState('')
  useEffect(() => {
    api
      .config()
      .then(setConfig)
      .catch((e) => setError(message(e)))
  }, [])
  if (!config)
    return (
      <div className="card">
        <Brand />
        <p>{error || '讀取設定中…'}</p>
        {error && <button onClick={() => location.reload()}>重新連線</button>}
      </div>
    )
  return (
    <Routes>
      <Route path="/" element={<Landing create={false} config={config} />} />
      <Route path="/new" element={<Landing create config={config} />} />
      <Route path="/p/:id/:view" element={<Project config={config} />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
export function Homebody() {
  const [router] = useState(() => createBrowserRouter([{ path: '*', element: <App /> }]))
  return <RouterProvider router={router} future={{ v7_startTransition: true }} />
}
