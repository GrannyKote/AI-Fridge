import { Link } from 'react-router-dom'
import '../styles/pilotDocuments.css'

export function PilotDocumentsLink() {
  return <Link className="pilot-documents-link" to="/privacy" target="_blank" rel="noopener noreferrer">
    Политика конфиденциальности и условия пилота
  </Link>
}
