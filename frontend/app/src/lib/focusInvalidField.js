export function focusInvalidField(form) {
  // Дождаться отрисовки сообщения и aria-describedby, не уводить фокус при вводе.
  requestAnimationFrame(() => {
    if (form.isConnected) form.querySelector('input[aria-invalid="true"]')?.focus()
  })
}
