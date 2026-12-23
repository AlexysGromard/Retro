import { Message } from './Message'

export function ApiMuette({ niveau, onReessayer }: { niveau?: 'h2'; onReessayer: () => void }) {
  return (
    <Message titre="Rétro ne répond pas" niveau={niveau} onReessayer={onReessayer}>
      Vérifiez qu'il est toujours lancé, avec <code>uv run python -m retro</code> ou <code>docker compose up -d</code>.
      L'écran se mettra à jour tout seul.
    </Message>
  )
}
