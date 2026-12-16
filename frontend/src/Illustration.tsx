// Axonometric drawing in local room coordinates, independent of WebGL.
const project = (x: number, y: number, h: number) => [315 + x - y, 116 + (x + y) * 0.48 - h]
const wall = ['#fffdf6', '#c0d3ca', '#ecf1e7']
const oak = ['#edd1a1', '#bb875a', '#d8a875']
const linen = ['#fffdf6', '#d2cabc', '#f4eddf']
const sage = ['#86b5a4', '#477e70', '#619685']
const clay = ['#f6b788', '#bb694c', '#e18c5e']
function block(x: number, y: number, z: number, w: number, d: number, h: number, colors = wall) {
  const a = project(x, y, z + h),
    b = project(x + w, y, z + h),
    c = project(x + w, y + d, z + h),
    e = project(x, y + d, z + h)
  const f = project(x + w, y, z),
    g = project(x + w, y + d, z),
    i = project(x, y + d, z)
  return (
    <g>
      <polygon points={[b, c, g, f].join(' ')} fill={colors[1]} />
      <polygon points={[e, c, g, i].join(' ')} fill={colors[2]} />
      <polygon points={[a, b, c, e].join(' ')} fill={colors[0]} />
    </g>
  )
}
function Plant({ x, y }: { x: number; y: number }) {
  const [u, v] = project(x, y, 0)
  return (
    <g transform={'translate(' + u + ' ' + v + ')'}>
      <ellipse cy="2" rx="19" ry="8" fill="#654929" opacity=".14" />
      <path d="M-13 -21 L-9 0 Q0 8 9 0 L13 -21" fill="#bb7054" />
      <ellipse cy="-21" rx="13" ry="5" fill="#815437" />
      {[-62, 55, 24, -23, 0].map((r, i) => (
        <path
          key={r}
          transform={'translate(0 -20) rotate(' + r + ') scale(' + (i + 5) / 9 + ')'}
          d="M0 0 Q-24 -24 0 -56 Q21 -26 0 0"
          fill={['#2c6857', '#559477', '#357a61', '#75a572', '#40875e'][i]}
        />
      ))}
    </g>
  )
}
export default function Illustration() {
  return (
    <svg className="illustration" viewBox="0 0 660 457" role="img" aria-label="雙房空間軸測示意圖">
      <defs>
        <pattern id="grid" width="48" height="23.04" patternUnits="userSpaceOnUse">
          <path d="M0 0L48 23.04 M0 23.04L48 0" stroke="#b8cebf" fill="none" strokeWidth=".6" />
        </pattern>
        <radialGradient id="fade">
          <stop offset=".55" stopColor="white" />
          <stop offset="1" stopColor="white" stopOpacity="0" />
        </radialGradient>
        <mask id="edge">
          <rect width="660" height="457" fill="url(#fade)" />
        </mask>
      </defs>
      <rect width="660" height="457" fill="url(#grid)" mask="url(#edge)" />
      <g strokeWidth=".55" stroke="#38534b" strokeLinejoin="round">
        <path d="M42 268L333 116L628 258L364 417Z" fill="#386554" opacity=".12" stroke="none" />
        {block(0, 0, -15, 310, 265, 15, ['#f4e3c8', '#698b7e', '#92b3a6'])}
        {Array.from({ length: 14 }, (_, i) => (
          <line
            key={i}
            x1={project(0, i * 18, 0)[0]}
            y1={project(0, i * 18, 0)[1]}
            x2={project(310, i * 18, 0)[0]}
            y2={project(310, i * 18, 0)[1]}
            stroke="#dcc5a4"
          />
        ))}
        {block(0, 0, 0, 310, 10, 100)}
        {block(0, 10, 0, 10, 255, 100)}
        {block(10, 43, 29, 3, 110, 61, ['#578379', '#a9d7db', '#578379'])}
        {[43, 80, 117, 151].map((y) => (
          <g key={y}>{block(13, y, 29, 2, 2, 61)}</g>
        ))}
        {block(10, 39, 26, 9, 119, 3, oak)}
        {block(34, 10, 30, 98, 6, 4, oak)}
        {block(40, 10, 34, 80, 4, 46, linen)}
        {block(45, 14, 39, 70, 1, 36, sage)}
        {block(28, 20, 0, 115, 133, 12, oak)}
        {block(28, 20, 12, 115, 133, 14, linen)}
        {[34, 89].map((x) => (
          <g key={x}>{block(x, 27, 26, 47, 24, 7, linen)}</g>
        ))}
        {block(26, 64, 26, 119, 90, 6, sage)}
        {block(26, 64, 32, 119, 16, 2, linen)}
        {block(15, 190, 0, 33, 64, 40, oak)}
        <Plant x={90} y={219} />
        {block(160, 10, 0, 9, 147, 100)}
        {block(160, 216, 0, 9, 49, 100)}
        {block(169, 46, 46, 2, 65, 38, oak)}
        {block(171, 49, 49, 1, 59, 32, linen)}
        {block(172, 55, 54, 1, 24, 18, clay)}
        {block(172, 85, 54, 1, 16, 11, sage)}
        {block(199, 13, 0, 86, 30, 27, oak)}
        {[201, 229, 257].map((x) => (
          <g key={x}>{block(x, 43, 3, 26, 1, 21, linen)}</g>
        ))}
        {block(214, 28, 27, 54, 2, 36, ['#25483e', '#365b51', '#345952'])}
        <Plant x={288} y={59} />
        {block(183, 79, 0, 110, 116, 1, linen)}
        {block(189, 84, 1, 98, 106, 1, ['#ebc9a5', '#ecd2b6', '#ecd2b6'])}
        {block(216, 98, 2, 47, 36, 14, oak)}
        {block(221, 106, 16, 18, 13, 3, sage)}
        {block(181, 149, 2, 111, 48, 13, sage)}
        {[190, 237].map((x) => (
          <g key={x}>{block(x, 149, 15, 45, 36, 6, sage)}</g>
        ))}
        {[181, 283].map((x) => (
          <g key={x}>{block(x, 149, 15, 9, 48, 15, sage)}</g>
        ))}
        {block(181, 185, 15, 111, 12, 25, sage)}
        {block(0, 255, 0, 310, 10, 9)}
        {block(300, 10, 0, 10, 245, 9)}
      </g>
      <g fill="none" stroke="#367c6d" strokeWidth="1">
        <path d="M42 263l-16 8m309 133l-16 8M34 262v11m291 129v11M29 264l303 146M625 268l16 7m-268 121l15 7m-9 0v-11m253-115v-11M374 400l265-131" />
      </g>
      <g fill="#307061" fontSize="13" fontFamily="monospace" letterSpacing="2">
        <text transform="translate(145 333) rotate(25.6)">9,600</text>
        <text transform="translate(497 355) rotate(-25.6)">8,400</text>
      </g>
    </svg>
  )
}
