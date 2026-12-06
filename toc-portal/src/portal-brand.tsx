import { brandMascotSrc } from "./brand-assets";

export function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <div className={`brandMark ${compact ? "compact" : ""}`}>
      <span className="brandSymbol"><img src={brandMascotSrc} alt="" /></span>
      <span>星辰模型开放平台</span>
    </div>
  );
}

export function BrandWordmark({ href, ariaLabel }: { href: string; ariaLabel?: string }) {
  return (
    <a className="publicWordmark" href={href} aria-label={ariaLabel}>
      <span className="publicWordmarkSymbol"><img src={brandMascotSrc} alt="" /></span>
      <span>星辰模型开放平台</span>
    </a>
  );
}
