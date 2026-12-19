import { createPortal } from "react-dom";
import {
  useLayoutEffect,
  useRef,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import { snapSheet, type Stop } from "./lib/plan/sheet";

const query = window.matchMedia?.("(max-width: 790px)");
function subscribe(update: () => void) {
  query?.addEventListener("change", update);
  return () => query?.removeEventListener("change", update);
}
export default function MobileSheet({
  children,
  name,
  context,
}: {
  children: ReactNode;
  name?: string | null;
  context?: string;
}) {
  const mobile = useSyncExternalStore(subscribe, () => !!query?.matches);
  // A canvas tap can reveal controls directly beneath the finger. Suppress
  // the synthetic click Safari/Chrome would send after the pointer gesture.
  useLayoutEffect(() => {
    if (!mobile) return;
    function finish(e: TouchEvent) {
      if (
        e.cancelable &&
        e.target instanceof Element &&
        e.target.closest("svg.plan, .viewer canvas")
      )
        e.preventDefault();
    }
    document.addEventListener("touchend", finish, { passive: false });
    return () => document.removeEventListener("touchend", finish);
  }, [mobile]);
  const [stop, setStop] = useState<Stop>(context ? "half" : "peek");
  const [last, setLast] = useState(context);
  const start = useRef<number>();

  const body = useRef<HTMLDivElement>(null);
  const [slot, setSlot] = useState<HTMLDivElement | null>(null);
  // Sibling panels (e.g. the 3D model panel) can portal their content into the sheet on phones.
  useLayoutEffect(() => {
    if (!mobile || !slot) return;
    slot.id = "mobile-sheet-slot";
    window.dispatchEvent(new Event("homebody:sheet-slot"));
    return () => {
      slot.removeAttribute("id");
      window.dispatchEvent(new Event("homebody:sheet-slot"));
    };
  }, [mobile, slot]);
  useLayoutEffect(() => {
    if (!mobile) return;
    function resetContent() {
      const panel = body.current;
      if (!panel) return;
      panel.scrollTop = 0;
      const styles = panel.querySelector<HTMLDetailsElement>(
        "details.style-panel",
      );
      if (styles) styles.open = false;
    }
    function open() {
      resetContent();
      setStop("half");
    }
    if (context) resetContent();
    window.addEventListener("homebody:open-sheet", open);
    return () => window.removeEventListener("homebody:open-sheet", open);
  }, [context, mobile]);
  if (last !== context) {
    setLast(context);
    if (context) setStop("half");
  }
  if (!mobile) return <>{children}</>;
  return (
    <div
      className="mobile-sheet"
      data-stop={stop}
      onClickCapture={(e) => {
        if ((e.target as HTMLElement).closest("details:not([open]) summary"))
          setStop("half");
      }}
    >
      <button
        className="sheet-handle"
        aria-expanded={stop !== "peek"}
        onPointerDown={(e) => {
          start.current = e.clientY;
          e.currentTarget.setPointerCapture(e.pointerId);
        }}
        onPointerMove={(e) => {
          if (start.current !== undefined)
            e.currentTarget.parentElement?.style.setProperty(
              "--drag",
              start.current - e.clientY + "px",
            );
        }}
        onPointerUp={(e) => {
          if (start.current !== undefined)
            setStop(snapSheet(stop, e.clientY - start.current));
          start.current = undefined;
        }}
        onLostPointerCapture={(e) => {
          e.currentTarget.parentElement?.style.removeProperty("--drag");
          start.current = undefined;
        }}
        onClick={(e) => {
          if (!e.detail) setStop(snapSheet(stop, 0));
        }}
      >
        {name || "目錄與裝潢"}
      </button>
      <div ref={body} className="sheet-body">
        {children}
        <div ref={setSlot} className="sheet-slot" />
      </div>
    </div>
  );
}

/** Renders children inline on desktop; on phones moves them into the workspace bottom sheet when one exists. */
export function MobileSheetPortal({ children }: { children: ReactNode }) {
  const mobile = useSyncExternalStore(subscribe, () => !!query?.matches);
  const [target, setTarget] = useState<HTMLElement | null>(null);
  useLayoutEffect(() => {
    if (!mobile) return;
    const find = () => setTarget(document.getElementById("mobile-sheet-slot"));
    find();
    window.addEventListener("homebody:sheet-slot", find);
    return () => window.removeEventListener("homebody:sheet-slot", find);
  }, [mobile]);
  if (!mobile) return <>{children}</>;
  if (target) return createPortal(children, target);
  return <div className="mobile-inline-panel">{children}</div>;
}
