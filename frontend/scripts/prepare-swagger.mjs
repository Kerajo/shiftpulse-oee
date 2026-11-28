import { copyFile, mkdir } from 'node:fs/promises'

const dist = new URL('.', import.meta.resolve('swagger-ui-dist/package.json'))
const destination = new URL('../public/docs/vendor/', import.meta.url)
const files = [
  'swagger-ui-bundle.js',
  'swagger-ui.css',
  'favicon-32x32.png',
  'LICENSE',
  'NOTICE',
  'swagger-ui-bundle.js.LICENSE.txt',
]

await mkdir(destination, { recursive: true })
for (const file of files) {
  await copyFile(new URL(file, dist), new URL(file, destination))
}
