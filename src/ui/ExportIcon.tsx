/** The reference design's Exportera glyph (upload arrow over a tray), 15px, stroke 1.6. */
export function ExportIcon({ size = 15 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 15V4M7.5 8.5L12 4l4.5 4.5M5 14v5h14v-5" />
    </svg>
  )
}
