export async function thumbnail(file) {
  if (!['image/jpeg','image/webp','image/png'].includes(file.type) || file.size > 8*1024*1024)
    throw Error('Выберите JPEG, PNG или WebP до 8 МБ.')
  const bitmap = await createImageBitmap(file)
  try {
    const canvas = document.createElement('canvas')
    const k = Math.min(1,480 / Math.max(bitmap.width, bitmap.height))
    canvas.width = Math.max(1,Math.round(bitmap.width*k))
    canvas.height = Math.max(1,Math.round(bitmap.height*k))
    canvas.getContext('2d').drawImage(bitmap,0,0,canvas.width,canvas.height)
    const photo = canvas.toDataURL('image/jpeg',0.74)
    if (photo.length > 200000) throw Error('Попробуйте фото меньшего размера.')
    return photo
  } finally { bitmap.close() }
}
