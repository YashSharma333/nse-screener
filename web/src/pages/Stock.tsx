import { Link, useParams } from 'react-router-dom'
import { isValidSymbol } from '@/api/useStock'
import { StockBody } from '@/components/stock/StockBody'

/** `/stock/:symbol`. The symbol comes from the URL, so it is checked against the API's rule before any request and shown as plain text. */
export default function Stock() {
  const raw = useParams().symbol ?? ''
  const valid = isValidSymbol(raw)
  const symbol = raw.trim().toUpperCase()
  return (
    <div className="grid gap-4">
      <h1 className="text-xl font-semibold">{valid ? symbol : 'Stock'}</h1>
      {valid ? (
        <StockBody symbol={symbol} condition={null} />
      ) : (
        <p className="text-sm">{`We have no data for ${raw}.`}</p>
      )}
      <Link to="/dashboard" className="w-fit text-sm underline">
        Back to Scans
      </Link>
    </div>
  )
}
