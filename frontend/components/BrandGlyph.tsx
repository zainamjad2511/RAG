import Image from "next/image";
import logo from "@/public/logo.jpg";

// Renders inside .brand-glyph (24px) / .empty-glyph (56px) - both are
// position:relative + overflow:hidden containers sized by CSS, so `fill`
// is the right next/image mode here rather than a fixed width/height that
// would only be correct for one of the two call sites.
export function BrandGlyph() {
  return <Image src={logo} alt="Aura" fill sizes="56px" style={{ objectFit: "cover" }} />;
}
