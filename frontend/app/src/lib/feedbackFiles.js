export const maxImages = 3
export const imageTypes = ['image/jpeg','image/jpg','image/png','image/webp','image/gif','image/heic','image/heif']

export function attachmentError(files, added) {
  if (files.length + added.length > maxImages)
    return 'Новые файлы не добавлены. Выберите не больше трёх изображений в сумме.'
  for (const file of added) {
    if (!imageTypes.includes(file.type)) return 'Новые файлы не добавлены. Нужен JPEG, PNG, WebP, GIF, HEIC или HEIF.'
    if (!file.size) return 'Новые файлы не добавлены. Один из файлов пуст.'
    if (file.size > 5 * 1024 * 1024) return 'Новые файлы не добавлены. Максимум 5 МБ на изображение.'
  }
  return ''
}
