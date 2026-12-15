import '@fontsource-variable/red-hat-display'
import './styles/global.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { Vehicule } from './pages/Vehicule'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Vehicule />
  </StrictMode>,
)
