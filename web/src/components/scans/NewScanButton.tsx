import { Plus } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Button } from '@/components/ui/button'

export function NewScanButton() {
  return (
    <Button asChild>
      <Link to="/scan/new">
        <Plus aria-hidden="true" />
        New scan
      </Link>
    </Button>
  )
}
