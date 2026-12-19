import { useEffect, useRef, useState } from 'react'
import { Camera, Video, UploadCloud } from 'lucide-react'
import { useCost, useWallet } from './Billing'
import { api } from './lib/api'
import type { ReconstructionConfig } from './lib/plan/types.gen'
import type { useJob } from './Jobs'

export function captureLabel(config: ReconstructionConfig) {
  return config.videoSupported ? '用照片/影片建立 3D' : '用照片建立 3D'
}

function Photo({ file }: { file: File }) {
  const [src, setSrc] = useState<string>()
  useEffect(() => {
    const url = URL.createObjectURL(file)
    setSrc(url)
    return () => URL.revokeObjectURL(url)
  }, [file])
  return <img src={src} alt={file.name} />
}
export default function Capture({
  id,
  config,
  job,
}: {
  id: string
  config: ReconstructionConfig
  job: ReturnType<typeof useJob>
}) {
  const [video, setVideo] = useState(false)
  const [files, setFiles] = useState<File[]>([])
  const [notes, setNotes] = useState('')
  const picker = useRef<HTMLInputElement>(null)
  const { token } = useWallet()
  const cost = useCost(video ? 'video_to_3d' : 'photo_to_3d')
  const formats = video ? '.mp4,.mov,.webm' : '.jpg,.jpeg,.png,.webp'
  const invalid =
    files.length > (video ? 1 : config.maxImages)
      ? video
        ? '只能上傳一段影片。'
        : '照片數量超過上限。'
      : files.some((f) => !formats.split(',').includes('.' + f.name.split('.').pop()?.toLowerCase()))
        ? '請確認格式，照片與影片需分開上傳。'
        : files.reduce((sum, file) => sum + file.size, 0) > config.maxUploadBytes
          ? '檔案總大小超過上限。'
          : ''
  return (
    <>
      <h2>{captureLabel(config)}</h2>
      <p>從房間各角落拍攝，讓相鄰畫面重疊，並拍到門窗、地板與天花板。請避開人臉、證件及私人資訊。</p>
      {config.videoSupported && (
        <div className="row">
          <button
            disabled={job.busy}
            className={!video ? 'active' : ''}
            onClick={() => {
              setVideo(false)
              setFiles([])
            }}
          >
            <Camera />
            多張照片
          </button>
          <button
            disabled={job.busy}
            className={video ? 'active' : ''}
            onClick={() => {
              setVideo(true)
              setFiles([])
            }}
          >
            <Video />
            短影片
          </button>
        </div>
      )}
      <input
        hidden
        type="file"
        ref={picker}
        multiple={!video}
        accept={formats}
        onChange={(e) => {
          setFiles(Array.from(e.target.files ?? []))
          e.target.value = ''
        }}
      />
      <button
        className="drop"
        disabled={job.busy}
        onClick={() => picker.current?.click()}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault()
          if (!job.busy) setFiles(Array.from(e.dataTransfer.files))
        }}
      >
        {files.length && !invalid && !video ? (
          <div className="photos">
            {files.map((file, i) => (
              <Photo key={i} file={file} />
            ))}
          </div>
        ) : (
          <UploadCloud />
        )}
        {files.length
          ? (video ? files[0].name : '已選 ' + files.length + ' 張照片') + ' · 重新選擇'
          : video
            ? '選擇一段影片'
            : '拖曳或選取房間照片'}
        <span>
          {video
            ? 'MP4、MOV、WebM · 最長 ' + config.maxVideoSeconds + ' 秒'
            : 'JPG、PNG、WebP · 1–' + config.maxImages + ' 張'}{' '}
          · 合計上限 {Math.floor(config.maxUploadBytes / 1048576)} MB
        </span>
      </button>
      {invalid && <p role="alert">{invalid}</p>}
      <label>
        已知尺寸或備註（選填）
        <input
          value={notes}
          disabled={job.busy}
          placeholder="例如：房門實測高度 2050 mm"
          maxLength={500}
          onChange={(e) => setNotes(e.target.value)}
        />
      </label>
      <p>
        {config.provider === 'mock' ? '示範模式僅回傳固定範例房間。' : '模型尺寸為估算值，請於現場核對。'}
        完成後可校正平面圖、擺放家具與查看立面圖。
      </p>
      {cost.notice}
      {job.status}
      <button
        className="primary"
        disabled={job.busy || !files.length || !!invalid || cost.blocked}
        onClick={() => job.start(() => api.reconstruct(id, files, notes, token))}
      >
        開始重建{cost.label}
      </button>
    </>
  )
}
