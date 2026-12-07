export function BrandLogo({ className = '', compact = false }) {
  return (
    <img
      className={`brand-logo ${className}`}
      src={compact ? '/header-logo.png' : '/products-home-logo.png'}
      alt="ПродуктыДома"
      width={compact ? 343 : 649}
      height={compact ? 287 : 495}
    />
  )
}
