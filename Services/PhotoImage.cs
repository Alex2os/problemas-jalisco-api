using StbImageSharp;
using StbImageWriteSharp;
using JaliscoProblemsAPI.Infrastructure;

namespace JaliscoProblemsAPI.Services;

internal static class PhotoImage
{
    public const int MaxBytes = 5 * 1024 * 1024;
    private static readonly SemaphoreSlim DecodeGate = new(2);

    public static byte[] Normalize(byte[] bytes, int? maxEdge = null)
    {
        // Restrict the decoder to JPEG/PNG signatures before parsing. No SVG, GIF, arbitrary files or animations.
        var jpeg = bytes.Length >= 4 && bytes[0] == 255 && bytes[1] == 216 && bytes[2] == 255;
        var png = bytes.AsSpan().StartsWith(new byte[] { 137, 80, 78, 71, 13, 10, 26, 10 });
        if (!jpeg && !png) throw new ReportOperationException(400, "Solo se admiten imágenes JPEG o PNG válidas.");
        try
        {
            using var stream = new MemoryStream(bytes, false);
            var info = ImageInfo.FromStream(stream);
            if (info is null || info.Value.Width <= 0 || info.Value.Height <= 0 || info.Value.Width > 6000 || info.Value.Height > 6000
                || (long)info.Value.Width * info.Value.Height > 12_000_000)
                throw new ReportOperationException(400, "La imagen supera el límite de 12 megapíxeles o 6000 píxeles por lado.");
            stream.Position = 0;
            var image = ImageResult.FromStream(stream, StbImageSharp.ColorComponents.RedGreenBlue);
            var (pixels, width, height) = maxEdge is int limit
                ? Resize(image, limit) : (image.Data, image.Width, image.Height);
            using var output = new MemoryStream();
            new ImageWriter().WriteJpg(pixels, width, height, StbImageWriteSharp.ColorComponents.RedGreenBlue, output, 85);
            if (output.Length > MaxBytes) throw new ReportOperationException(400, "La imagen procesada supera 5 MB. Reduce su tamaño.");
            return output.ToArray();
        }
        catch (ReportOperationException) { throw; }
        catch (Exception error) when (error is not OutOfMemoryException)
        { throw new ReportOperationException(400, "La imagen está dañada o no es compatible."); }
    }
    public static async Task<byte[]> ReadAndNormalizeAsync(IFormFile file, CancellationToken cancellationToken, int? maxEdge = null)
    {
        if (file.Length <= 0 || file.Length > MaxBytes) throw new ReportOperationException(400, "Cada foto debe ocupar entre 1 byte y 5 MB.");
        await DecodeGate.WaitAsync(cancellationToken);
        try
        {
            await using var input = file.OpenReadStream();
            using var bytes = new MemoryStream();
            // Bound the actual stream as well as the declared multipart length.
            var buffer = new byte[81920];
            int read;
            while ((read = await input.ReadAsync(buffer, cancellationToken)) > 0)
            {
                if (bytes.Length + read > MaxBytes) throw new ReportOperationException(400, "Cada foto debe ocupar como máximo 5 MB.");
                bytes.Write(buffer, 0, read);
            }
            cancellationToken.ThrowIfCancellationRequested();
            return Normalize(bytes.ToArray(), maxEdge);
        }
        finally { DecodeGate.Release(); }
    }

    private static (byte[] Pixels, int Width, int Height) Resize(ImageResult image, int maxEdge)
    {
        var edge = Math.Max(image.Width, image.Height);
        if (edge <= maxEdge) return (image.Data, image.Width, image.Height);
        var width = Math.Max(1, image.Width * maxEdge / edge);
        var height = Math.Max(1, image.Height * maxEdge / edge);
        var pixels = new byte[width * height * 3];
        // Average the source pixels covered by each output pixel.
        for (var y = 0; y < height; y++)
        {
            var top = y * image.Height / height;
            var bottom = (y + 1) * image.Height / height;
            for (var x = 0; x < width; x++)
            {
                var left = x * image.Width / width;
                var right = (x + 1) * image.Width / width;
                var red = 0;
                var green = 0;
                var blue = 0;
                for (var row = top; row < bottom; row++)
                {
                    for (var column = left; column < right; column++)
                    {
                        var offset = (row * image.Width + column) * 3;
                        red += image.Data[offset];
                        green += image.Data[offset + 1];
                        blue += image.Data[offset + 2];
                    }
                }
                var count = (bottom - top) * (right - left);
                var target = (y * width + x) * 3;
                pixels[target] = (byte)(red / count);
                pixels[target + 1] = (byte)(green / count);
                pixels[target + 2] = (byte)(blue / count);
            }
        }
        return (pixels, width, height);
    }
}
