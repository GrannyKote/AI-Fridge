// Локальные производные распространяются на тех же условиях, что оригиналы.
const images = {
  10: ['Syrniki.jpg','Juerg Vollmer, кадрирование Off-shell','by-sa','2.0'],
  22: ['Ukrainian_borscht.jpg','Nillerdk','by','3.0'],
  34: ['Plov_Tashkent.jpg','Ekrem Canli','by-sa','3.0'],
  59: ['Ukrainian_potato_pancakes.jpg','Kagor','by-sa','3.0'],
  77: ['Greek_salad.jpg','pastitio','by','2.0'],
  79: ['Insalata_caprese.jpg','Pantone801','by-sa','3.0'],
}
export function dishPhoto(id) {
  if (!Object.hasOwn(images,id)) return null
  const [file,author,type,version] = images[id]
  return {src:'/dishes/'+id+'.webp',author,
    source:'https://commons.wikimedia.org/wiki/File:'+file,
    licence:'CC '+type.toUpperCase()+' '+version,
    terms:'https://creativecommons.org/licenses/'+type+'/'+version+'/'}
}
