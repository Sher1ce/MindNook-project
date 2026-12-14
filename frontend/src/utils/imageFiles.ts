export const MAX_CHAT_IMAGE_BYTES = 20 * 1024 * 1024;
export const imageAccept = "image/png,image/jpeg,image/webp,image/bmp";
export function isSupportedImage(file: File) {
  return imageAccept.split(",").includes(file.type) || (!file.type && /\.(png|jpe?g|webp|bmp)$/i.test(file.name));
}
export function imageFileError(file: File): string | null {
  if (!isSupportedImage(file)) return "仅支持 PNG、JPEG、WebP、BMP 图片";
  if (!file.size) return "图片文件为空，请重新选择";
  if (file.size > 10 * 1024 * 1024) return "单张图片不能超过 10MB";
  return null;
}
