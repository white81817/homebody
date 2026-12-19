import { MobileSheetPortal } from "./MobileSheet";
import { lazy, Suspense, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Box, Ruler, Sparkles } from "lucide-react";
import { useJob } from "./Jobs";
import { useCost, useWallet } from "./Billing";
import { api, message } from "./lib/api";
import type {
  CrossCheck,
  JobResponse,
  PlanWarning,
} from "./lib/plan/types.gen";
import type { Tools } from "./Workspace";

const Viewer = lazy(() => import("./Viewer"));
const AssetViewer = lazy(() => import("./AssetViewer"));

function Accuracy({
  confidence,
  error,
  scale,
  warnings = [],
}: {
  confidence?: number | null;
  error?: number | null;
  scale?: string | null;
  warnings?: PlanWarning[];
}) {
  return (
    <section>
      <h3>
        <Ruler />
        模型估算
      </h3>
      {warnings.some((w) => w.code === "DEMO_RESULT") && (
        <strong className="demo-badge">示範結果 · DEMO_RESULT</strong>
      )}
      {confidence != null && (
        <div className="accuracy">
          模型自評信心 <b>{Math.round(confidence * 100)}%</b>
        </div>
      )}
      {error != null && (
        <div className="accuracy">
          預估尺寸誤差 <b>約 {error} mm</b>
        </div>
      )}
      {scale && <p>比例依據：{scale}</p>}
      {warnings
        .filter((w) => w.code !== "MODEL_DIMENSION_MISMATCH")
        .map((w, i) => (
          <p className="model-note" key={i}>
            {w.message}
          </p>
        ))}
    </section>
  );
}

function Comparison({
  id,
  model,
  saved,
  version,
}: {
  id: string;
  model: JobResponse;
  saved: boolean;
  version: number;
}) {
  const { token } = useWallet();
  const [check, setCheck] = useState<CrossCheck | null | undefined>(
    model.result?.crossCheck,
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function recheck() {
    setBusy(true);
    setError("");
    try {
      setCheck(await api.crosscheck(id, model.id, token));
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section>
      <h3>尺寸比對</h3>
      {check && (
        <>
          <p>
            {check.planVersion == null
              ? "生成時草稿"
              : "平面版本 " + check.planVersion}{" "}
            · 已比對 {check.compared} 項<br />
            容許誤差為 {check.toleranceMm} mm 或 {check.tolerancePct}
            %，取較大值。
          </p>
          <b>
            {check.mismatches.length
              ? check.mismatches.length + " 項超出容許誤差"
              : check.compared
                ? "尺寸皆在容許誤差內"
                : "無可比對的尺寸"}
          </b>
          {check.mismatches.map((m, i) => (
            <div className="difference" key={i}>
              <b>
                {m.subject === "overall"
                  ? "整體"
                  : m.subject.replace(/^room:/, "")}{" "}
                · {{ width: "長", depth: "寬", height: "高" }[m.dimension]} ·{" "}
                {m.source === "glb" ? "GLB" : "結構資料"}
              </b>
              <p>
                平面 {m.planMm} mm ／ 模型 {m.modelMm} mm
                <br />
                差異 {m.diffMm > 0 ? "+" : ""}
                {m.diffMm} mm（{m.diffPct}%）
              </p>
            </div>
          ))}
          {!!check.unmatchedRooms.length && (
            <p>找不到同名空間：{check.unmatchedRooms.join("、")}</p>
          )}
        </>
      )}
      {saved && check?.planVersion !== version && (
        <p className="model-note">請重新比對最新儲存的平面。</p>
      )}
      <button disabled={!saved || busy} onClick={recheck}>
        {busy ? "比對中…" : "重新比對已儲存平面 · 免費"}
      </button>
      {error && <p role="alert">{error}</p>}
    </section>
  );
}

type Props = {
  tools: Tools;
  enabled: boolean;
  saved: boolean;
  version: number;
  blocked?: ReactNode;
};
export default function ModelView(props: Props) {
  const info = props.tools.plan.reconstruction;
  if (info) return <ModelScene {...props} />;
  return <FloorModel {...props} />;
}
function FloorModel(props: Props) {
  const job = useJob(props.tools.plan.id, true);
  return <ModelScene {...props} job={job} />;
}
function ModelScene({
  tools,
  enabled,
  saved,
  version,
  blocked,
  job,
}: Props & { job?: ReturnType<typeof useJob> }) {
  const { plan } = tools;
  const { token } = useWallet();
  const cost = useCost("astra_model");
  const info = plan.reconstruction;
  const model = job?.result;
  const result = model?.result;
  const assets = info?.assets ?? result?.assets ?? [];
  // Blender's export follows any provider GLB and is the one used by the cross-check.
  const glb = assets.filter((asset) => asset.kind === "glb").pop();
  const [editing, setEditing] = useState<string>();
  const empty = !plan.walls?.length && !plan.rooms?.length;
  const showAsset = !blocked && glb && editing !== glb.id;
  const display = showAsset ? (
    <AssetViewer key={glb.id} id={plan.id} assetId={glb.id} />
  ) : (
    (blocked ?? <Viewer {...tools} />)
  );
  return (
    <div className="workarea">
      <Suspense fallback={<p>建立 3D 空間中…</p>}>{display}</Suspense>
      {(info || enabled || model) && (
        <MobileSheetPortal>
          <aside className="model-panel">
            <section>
              <h3>
                <Box />
                {info
                  ? (info.input === "video" ? "影片" : "照片") + "重建"
                  : "平面圖建模"}
              </h3>
              {!blocked && glb && (
                <div className="model-toggle">
                  <button
                    aria-pressed={showAsset}
                    onClick={() => setEditing(undefined)}
                  >
                    AI 3D 模型
                  </button>
                  <button
                    aria-pressed={!showAsset}
                    onClick={() => setEditing(glb.id)}
                  >
                    可編輯幾何
                  </button>
                </div>
              )}
              <p>
                尺寸、家具與立面圖皆以可編輯幾何為準。AI
                模型僅供參考，不會隨編輯更新。
              </p>
              {(info || model) && !glb && (
                <p className="model-note">
                  此工作未產生 GLB，僅顯示可編輯幾何。
                </p>
              )}
              {info ? (
                <Link className="primary" to={"/p/" + plan.id + "/edit"}>
                  回到平面校正
                </Link>
              ) : (
                job &&
                enabled && (
                  <>
                    <button
                      className="primary"
                      disabled={
                        !!blocked || empty || !saved || job.busy || cost.blocked
                      }
                      onClick={() =>
                        job.start(() => api.model3d(plan.id, token))
                      }
                    >
                      <Sparkles />
                      AI 高品質 3D 模型{cost.label}
                    </button>
                    {cost.notice}
                    {job.status}
                  </>
                )
              )}
              {empty && job && (
                <p>請先畫出牆面並儲存平面圖，再建立 3D 模型。</p>
              )}
              {!empty && !saved && job && (
                <p>請先完成儲存，再建立模型或比對。</p>
              )}
            </section>
            {model && (
              <Comparison
                key={model.id}
                model={model}
                id={plan.id}
                saved={saved}
                version={version}
              />
            )}
            {info ? (
              <Accuracy
                confidence={info.confidence}
                error={info.estimatedErrorMm}
                scale={info.scaleReference}
                warnings={plan.scan?.warnings}
              />
            ) : (
              result && (
                <Accuracy
                  confidence={result.confidence}
                  error={result.estimatedErrorMm}
                  warnings={result.warnings?.map((w) =>
                    w.code === "DEMO_RESULT"
                      ? { ...w, message: "示範模式依平面圖尺寸產生比對資料。" }
                      : w,
                  )}
                />
              )
            )}
          </aside>
        </MobileSheetPortal>
      )}
    </div>
  );
}
