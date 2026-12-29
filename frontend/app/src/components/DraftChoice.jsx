export function DraftChoice({ saved, onResume, onDiscard }) {
  return <section className="draft-choice" aria-label="Незавершённый ввод">
    <p>На этом устройстве есть черновик{saved.name && ' «' + saved.name + '»'}. Продолжить?</p>
    <button type="button" className="btn btn--primary" onClick={onResume}>Восстановить</button>
    <button type="button" className="btn btn--ghost" onClick={onDiscard}>Удалить черновик</button>
  </section>
}
