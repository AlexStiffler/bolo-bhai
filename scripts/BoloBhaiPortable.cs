using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;

internal static class BoloBhaiPortable
{
    [STAThread]
    private static void Main()
    {
        try
        {
            string local = Environment.GetEnvironmentVariable("LOCALAPPDATA");
            if (String.IsNullOrEmpty(local))
                local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);

            string cache = Path.GetFullPath(Path.Combine(local, "BoloBhai", "portable"));
            Directory.CreateDirectory(cache);
            string release = Path.Combine(cache, ReleaseInfo.Id);

            using (var mutex = new Mutex(false, @"Local\BoloBhaiPortable-" + ReleaseInfo.Id))
            {
                try
                {
                    mutex.WaitOne();
                }
                catch (AbandonedMutexException)
                {
                    // A prior extraction exited. The current process owns the lock.
                }

                try
                {
                    if (!Directory.Exists(release))
                        Unpack(cache, release);
                }
                finally
                {
                    mutex.ReleaseMutex();
                }
            }

            string app = Path.Combine(release, "BoloBhai", "BoloBhai.exe");
            if (!File.Exists(app))
                throw new IOException("The extracted BoloBhai executable is missing.");

            using (Process.Start(new ProcessStartInfo
            {
                FileName = app,
                WorkingDirectory = Path.GetDirectoryName(app),
                UseShellExecute = false
            }))
            {
            }
        }
        catch (Exception error)
        {
            MessageBox.Show("Bolo Bhai could not start.\n\n" + error.Message,
                "Bolo Bhai", MessageBoxButtons.OK, MessageBoxIcon.Error);
            Environment.ExitCode = 1;
        }
    }

    private static void Unpack(string cache, string release)
    {
        string stage = Path.Combine(cache, "unpacking-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(stage);
        try
        {
            using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("BoloBhai.zip"))
            {
                if (stream == null)
                    throw new IOException("The embedded BoloBhai bundle is missing.");
                using (var archive = new ZipArchive(stream, ZipArchiveMode.Read))
                    archive.ExtractToDirectory(stage);
            }

            string entry = Path.Combine(stage, "BoloBhai", "BoloBhai.exe");
            if (!File.Exists(entry))
                throw new IOException("The bundled BoloBhai executable is missing.");
            Directory.Move(stage, release);
        }
        finally
        {
            string safePrefix = cache + Path.DirectorySeparatorChar + "unpacking-";
            if (Path.GetFullPath(stage).StartsWith(safePrefix, StringComparison.OrdinalIgnoreCase)
                && Directory.Exists(stage))
            {
                try { Directory.Delete(stage, true); }
                catch (IOException) { }
                catch (UnauthorizedAccessException) { }
            }
        }
    }
}

