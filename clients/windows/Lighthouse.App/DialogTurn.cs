using Microsoft.UI.Xaml.Controls;

namespace Lighthouse;

/// <summary>Dialogs one after the other. WinUI throws when a second one opens over the first, which ended the app.</summary>
internal static class DialogTurn
{
    // all on the UI thread, so nothing here is locked
    private static readonly List<ContentDialog> Line = [];       // the first one is on screen
    private static readonly Dictionary<ContentDialog, TaskCompletionSource> Waiting = [];

    /// <summary>Show it now, or when those before it are closed. One that is already up or waiting under the same title is
    /// not asked again (a shortcut pressed twice): that answers None.</summary>
    public static async Task<ContentDialogResult> ShowInTurnAsync(this ContentDialog dialog)
    {
        if (dialog.Title is string title && Line.Any(d => d.Title as string == title)) return ContentDialogResult.None;
        Line.Add(dialog);
        try
        {
            if (Line.Count > 1)
            {
                var turn = new TaskCompletionSource();
                Waiting[dialog] = turn;
                await turn.Task;
                if (!Line.Contains(dialog)) return ContentDialogResult.None;      // no longer wanted
            }
            return await dialog.ShowAsync();
        }
        finally
        {
            Line.Remove(dialog);
            if (Line.Count > 0 && Waiting.Remove(Line[0], out var next)) next.TrySetResult();
        }
    }

    /// <summary>Close it, also when it has not had its turn yet.</summary>
    public static void HideInTurn(this ContentDialog dialog)
    {
        if (Waiting.Remove(dialog, out var turn)) { Line.Remove(dialog); turn.TrySetResult(); }
        else dialog.Hide();
    }
}
