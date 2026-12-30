import type { ReactNode } from 'react';

/** 内联 SVG 图标集（不引 icon 字体 / CDN，全部 stroke=currentColor） */
export type IconName =
  | 'box' | 'upload' | 'doc' | 'key' | 'gear' | 'lock' | 'logout'
  | 'eye' | 'eye-off' | 'search' | 'download' | 'chevron' | 'close'
  | 'copy' | 'refresh' | 'trash' | 'clock' | 'check' | 'alert' | 'pin' | 'info';

const P: Record<IconName, ReactNode> = {
  box: (
    <>
      <path d="M20.5 7.6 12 3.1 3.5 7.6v8.9L12 21l8.5-4.5V7.6Z" />
      <path d="M3.5 7.6 12 12l8.5-4.4" />
      <path d="M12 12v9" />
    </>
  ),
  upload: (
    <>
      <path d="M12 16.5V4" />
      <path d="m7 9 5-5 5 5" />
      <path d="M4.5 15.5v2.5a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-2.5" />
    </>
  ),
  doc: (
    <>
      <path d="M14 3.5H7.5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h9a2 2 0 0 0 2-2V8l-5.5-4.5Z" />
      <path d="M14 3.5V8h4.5" />
      <path d="M9 13h6M9 16.5h4" />
    </>
  ),
  key: (
    <>
      <circle cx="8" cy="12" r="3.8" />
      <path d="M11.8 12H21" />
      <path d="M17.6 12v3.2M20.2 12v2.2" />
    </>
  ),
  gear: (
    <>
      <path d="M4 7.5h9M17.5 7.5H20M4 16.5h3M11.5 16.5H20" />
      <circle cx="15.2" cy="7.5" r="2.3" />
      <circle cx="9.2" cy="16.5" r="2.3" />
    </>
  ),
  lock: (
    <>
      <rect x="4.6" y="10.4" width="14.8" height="10.1" rx="2.6" />
      <path d="M8.2 10.4V7.9a3.8 3.8 0 0 1 7.6 0v2.5" />
    </>
  ),
  logout: (
    <>
      <path d="M10 5H6.8a1.8 1.8 0 0 0-1.8 1.8v10.4A1.8 1.8 0 0 0 6.8 19H10" />
      <path d="m15 8.5 3.5 3.5L15 15.5" />
      <path d="M9 12h9.3" />
    </>
  ),
  eye: (
    <>
      <path d="M2.8 12S6.4 5.8 12 5.8 21.2 12 21.2 12 17.6 18.2 12 18.2 2.8 12 2.8 12Z" />
      <circle cx="12" cy="12" r="2.9" />
    </>
  ),
  'eye-off': (
    <>
      <path d="M3.2 12S6.6 6.4 12 6.4c1.6 0 3 .5 4.3 1.2" />
      <path d="M19.4 9.4c1.2 1.6 1.8 2.6 1.8 2.6s-3.6 5.6-9.2 5.6c-1.3 0-2.5-.3-3.6-.8" />
      <path d="M10 13.6a2.9 2.9 0 0 0 4-3.9" />
      <path d="m4 4 16 16" />
    </>
  ),
  search: (
    <>
      <circle cx="11" cy="11" r="6.4" />
      <path d="m15.8 15.8 4.4 4.4" />
    </>
  ),
  download: (
    <>
      <path d="M12 4v11" />
      <path d="m7.6 10.6 4.4 4.4 4.4-4.4" />
      <path d="M5 19.4h14" />
    </>
  ),
  chevron: <path d="m9.5 5.5 6.5 6.5-6.5 6.5" />,
  close: <path d="m6.2 6.2 11.6 11.6M17.8 6.2 6.2 17.8" />,
  copy: (
    <>
      <rect x="9.2" y="9.2" width="10.6" height="10.6" rx="2.6" />
      <path d="M14.8 5.9A2.4 2.4 0 0 0 12.4 3.5H6.9A2.4 2.4 0 0 0 4.5 5.9v5.5a2.4 2.4 0 0 0 2.4 2.4" />
    </>
  ),
  refresh: (
    <>
      <path d="M20 12a8 8 0 1 1-2.3-5.6" />
      <path d="M20 4.4v4.6h-4.6" />
    </>
  ),
  trash: (
    <>
      <path d="M4.8 7.2h14.4" />
      <path d="M9.6 7.2V5.6A1.6 1.6 0 0 1 11.2 4h1.6a1.6 1.6 0 0 1 1.6 1.6v1.6" />
      <path d="m6.6 7.2.8 10.9a2 2 0 0 0 2 1.9h5.2a2 2 0 0 0 2-1.9l.8-10.9" />
    </>
  ),
  clock: (
    <>
      <circle cx="12" cy="12" r="8.4" />
      <path d="M12 7.4V12l3.1 2" />
    </>
  ),
  check: <path d="m5 12.6 4.6 4.6L19 7.6" />,
  alert: (
    <>
      <path d="M12 4.2 3.4 19.8h17.2L12 4.2Z" />
      <path d="M12 10v4.2M12 17.2h.01" />
    </>
  ),
  pin: (
    <>
      <path d="M12 20.8s6.4-5.8 6.4-10.3a6.4 6.4 0 1 0-12.8 0C5.6 15 12 20.8 12 20.8Z" />
      <circle cx="12" cy="10.2" r="2.4" />
    </>
  ),
  info: (
    <>
      <circle cx="12" cy="12" r="8.4" />
      <path d="M12 11v5.2M12 7.8h.01" />
    </>
  ),
};

export default function Icon({
  name, size = 20, className,
}: { name: IconName; size?: number; className?: string }) {
  return (
    <svg
      className={className} width={size} height={size} viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth={1.75} strokeLinecap="round" strokeLinejoin="round"
      aria-hidden="true" focusable="false"
    >
      {P[name]}
    </svg>
  );
}
