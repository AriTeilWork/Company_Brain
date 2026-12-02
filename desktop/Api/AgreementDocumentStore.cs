using System;
using System.IO;
using System.Text;

namespace CompanyBrain.Client.Api;

// Agreement PDFs are opened in the platform's own PDF viewer, which needs a
// file on disk. Files are written to one app-specific temporary folder with a
// safe generated name, and old files are removed:
//   - before each new download, files older than MaxAge are deleted;
//   - when the app exits, DeleteAll removes the rest. A file still open in a
//     viewer cannot be deleted on Windows; it is removed on a later run.
public sealed class AgreementDocumentStore
{
    public static readonly TimeSpan MaxAge = TimeSpan.FromDays(1);

    public AgreementDocumentStore(string? directory = null) =>
        DirectoryPath = directory ?? Path.Combine(Path.GetTempPath(), "CompanyBrain", "agreements");

    public string DirectoryPath { get; }

    public FileInfo Save(string agreementId, byte[] content)
    {
        DeleteOlderThan(MaxAge);
        Directory.CreateDirectory(DirectoryPath);
        // A random suffix keeps two downloads of the same agreement apart,
        // even while an earlier copy is still open in a viewer.
        var path = Path.Combine(DirectoryPath, $"{SafeFileName(agreementId)}-{Guid.NewGuid():N}.pdf");
        using (var stream = new FileStream(path, FileMode.CreateNew, FileAccess.Write))
            stream.Write(content);
        return new FileInfo(path);
    }

    public void DeleteAll() => DeleteOlderThan(TimeSpan.Zero);

    public void DeleteOlderThan(TimeSpan age)
    {
        if (!Directory.Exists(DirectoryPath))
            return;

        var cutoff = DateTime.UtcNow - age;
        foreach (var file in Directory.EnumerateFiles(DirectoryPath, "*.pdf"))
        {
            try
            {
                if (File.GetLastWriteTimeUtc(file) <= cutoff)
                    File.Delete(file);
            }
            catch (IOException)
            {
                // Still open in a viewer; try again later.
            }
            catch (UnauthorizedAccessException)
            {
            }
        }
    }

    // Only letters, digits, '-' and '_' are kept, so an agreement ID can never
    // change the folder or the file type.
    public static string SafeFileName(string agreementId)
    {
        var builder = new StringBuilder();
        foreach (var character in agreementId)
        {
            if (builder.Length == 60)
                break;
            builder.Append(char.IsAsciiLetterOrDigit(character) || character is '-' or '_' ? character : '_');
        }

        return builder.Length == 0 ? "agreement" : builder.ToString();
    }
}
