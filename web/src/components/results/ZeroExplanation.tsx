import type { ZeroExplanation as Explanation } from '@/model/explainZero'

/** Why a scan found nothing. Plain text only: rule text can come from imported files. */
export function ZeroExplanation({ explanation }: { explanation: Explanation }) {
  return (
    <div
      role="region"
      aria-label="Why there are no matches"
      className="rounded-md border bg-muted/40 p-4 text-sm"
    >
      <p>{explanation.headline}</p>
      {explanation.blockers.length > 0 && (
        <ul className="mt-2 list-disc pl-5">
          {explanation.blockers.map((b) => (
            <li key={`${b.path}|${b.series}`}>
              {`${b.text}: ${String(b.passing)} of ${String(b.scanned)} ${b.series} stocks pass`}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
