using System;
using System.IO;
using System.Linq;
using System.Text;

namespace CompanyBrain.Client.Api;

// Agreement PDFs are opened in the platform's own PDF viewer, which needs a
// file on disk.
//
// Privacy: files go to the current user's own application-data folder
// (%LOCALAPPDATA% on Windows, ~/.local/share on Linux, ~/Library/Application
// Support on macOS), never to a shared temp folder such as /tmp. On Unix the
// folders are created as 0700 and the files as 0600, so only the current user
// can read them. On Windows the folder is already private to the user.
//
// Each running client gets its own instance folder, so one instance never
// deletes another instance's documents:
//   - before each download, files older than MaxAge are deleted from every
//     instance folder, and empty folders left by earlier runs are removed;
//   - when the app exits, DeleteAll removes only this instance's folder. A file
//     still open in a viewer cannot be deleted on Windows; a later run removes
//     it once it is older than MaxAge.
public sealed class AgreementDocumentStore
{
    public static readonly TimeSpan MaxAge = TimeSpan.FromDays(1);

    private const UnixFileMode PrivateDirectoryMode =
        UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute;
    private const UnixFileMode PrivateFileMode = UnixFileMode.UserRead | UnixFileMode.UserWrite;

    public AgreementDocumentStore(string? rootDirectory = null)
    {
        RootPath = Path.GetFullPath(rootDirectory ?? DefaultRootPath());
        DirectoryPath = Path.Combine(RootPath, Guid.NewGuid().ToString("N"));
    }

    // Shared by all instances of the current user.
    public string RootPath { get; }

    // This instance only.
    public string DirectoryPath { get; }

    public static string DefaultRootPath() => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData,
            Environment.SpecialFolderOption.Create),
        "CompanyBrain", "agreements");

    public FileInfo Save(string agreementId, byte[] content)
    {
        CreatePrivateDirectory(RootPath);
        DeleteOlderThan(MaxAge);

        // A random suffix keeps two downloads of the same agreement apart,
        // even while an earlier copy is still open in a viewer.
        var path = Path.Combine(DirectoryPath, $"{SafeFileName(agreementId)}-{Guid.NewGuid():N}.pdf");
        var options = new FileStreamOptions { Mode = FileMode.CreateNew, Access = FileAccess.Write };
        if (!OperatingSystem.IsWindows())
            options.UnixCreateMode = PrivateFileMode;

        CreatePrivateDirectory(DirectoryPath);
        try
        {
            WriteFile(path, options, content);
        }
        catch (DirectoryNotFoundException)
        {
            // Another instance removed this folder while it was empty; create it again.
            CreatePrivateDirectory(DirectoryPath);
            WriteFile(path, options, content);
        }

        return new FileInfo(path);
    }

    private static void WriteFile(string path, FileStreamOptions options, byte[] content)
    {
        using var stream = new FileStream(path, options);
        stream.Write(content);
    }

    // Removes this instance's folder only; other running clients keep theirs.
    public void DeleteAll()
    {
        DeleteFilesOlderThan(DirectoryPath, TimeSpan.Zero);
        TryDeleteDirectory(DirectoryPath);
    }

    public void DeleteOlderThan(TimeSpan age)
    {
        DeleteFilesOlderThan(DirectoryPath, age);
        if (!Directory.Exists(RootPath))
            return;

        // In other instances' folders only files older than the limit are
        // removed, so a running client's recent documents stay. A folder is
        // removed once it is empty (for example after a crash).
        foreach (var directory in Directory.EnumerateDirectories(RootPath))
        {
            if (Path.GetFullPath(directory) == DirectoryPath)
                continue;
            DeleteFilesOlderThan(directory, age);
            TryDeleteDirectory(directory);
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

    private static void CreatePrivateDirectory(string path)
    {
        if (OperatingSystem.IsWindows())
        {
            Directory.CreateDirectory(path);
            return;
        }

        Directory.CreateDirectory(path, PrivateDirectoryMode);
        // Also tighten a folder that an older version created with default permissions.
        File.SetUnixFileMode(path, PrivateDirectoryMode);
    }

    private static void DeleteFilesOlderThan(string directory, TimeSpan age)
    {
        if (!Directory.Exists(directory))
            return;

        var cutoff = DateTime.UtcNow - age;
        foreach (var file in Directory.EnumerateFiles(directory, "*.pdf"))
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

    private static void TryDeleteDirectory(string directory)
    {
        try
        {
            // Not recursive: a folder that still holds an open file stays.
            if (Directory.Exists(directory) && !Directory.EnumerateFileSystemEntries(directory).Any())
                Directory.Delete(directory);
        }
        catch (IOException)
        {
        }
        catch (UnauthorizedAccessException)
        {
        }
    }
}
