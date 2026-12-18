export default function BrandLabel({ reverse = false }: { reverse?: boolean }) {
  return (
    <>
      <img src={reverse ? '/logo-mark-reverse.svg' : '/logo-mark.svg'} alt="Homebody" />
      <span className="wordmark" aria-hidden="true">Homebody</span>
      <span>空間規劃</span>
    </>
  )
}
