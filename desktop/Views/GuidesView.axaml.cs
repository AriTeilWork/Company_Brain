using System;
using System.ComponentModel;
using System.Threading.Tasks;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Threading;
using CompanyBrain.Client.Api;
using CompanyBrain.Client.ViewModels;

namespace CompanyBrain.Client.Views;

public partial class GuidesView : UserControl
{
    private MainViewModel? _viewModel;
    private RenderedGuideMarkdown? _renderedGuide;

    public GuidesView()
    {
        InitializeComponent();
        DataContextChanged += OnDataContextChanged;
    }

    private void OnDataContextChanged(object? sender, EventArgs e)
    {
        if (_viewModel is not null)
            _viewModel.PropertyChanged -= OnViewModelPropertyChanged;

        _viewModel = DataContext as MainViewModel;
        if (_viewModel is not null)
            _viewModel.PropertyChanged += OnViewModelPropertyChanged;

        RenderCurrentGuide();
        ScrollToHeading(_viewModel?.GuideHeadingFragment);
    }

    private void OnViewModelPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(MainViewModel.CurrentGuide))
            RenderCurrentGuide();
        else if (e.PropertyName == nameof(MainViewModel.GuideHeadingFragment))
            ScrollToHeading(_viewModel?.GuideHeadingFragment);
    }

    private void RenderCurrentGuide()
    {
        MarkdownContent.Children.Clear();
        _renderedGuide = null;
        if (_viewModel?.CurrentGuide is not { } guide)
            return;

        _renderedGuide = GuideMarkdownRenderer.Render(guide.MarkdownBody, OnMarkdownLinkClick);
        MarkdownContent.Children.Add(_renderedGuide.Content);
        MarkdownScrollViewer.Offset = new Vector(0, 0);
    }

    private void ScrollToHeading(string? fragment)
    {
        if (string.IsNullOrEmpty(fragment)
            || _renderedGuide is null
            || !_renderedGuide.Headings.TryGetValue(fragment, out var heading))
        {
            return;
        }

        Dispatcher.UIThread.Post(() => heading.BringIntoView(), DispatcherPriority.Background);
    }

    private void OnMarkdownLinkClick(HyperlinkButton button)
    {
        if (button.Tag is not string link)
            return;

        if (GuideLinkTarget.TryParseLocalFragment(link, out var fragment))
        {
            ScrollToHeading(fragment);
            return;
        }

        if (GuideLinkTarget.TryParseInternal(link, out _, out _, out _))
        {
            _viewModel?.OpenGuideLinkCommand.Execute(link);
            return;
        }

        if (GuideLinkTarget.TryParseExternalHttps(link, out var uri) && uri is not null)
            _ = LaunchExternalLinkAsync(uri);
    }

    private async Task LaunchExternalLinkAsync(Uri uri)
    {
        var topLevel = TopLevel.GetTopLevel(this);
        if (topLevel is null)
        {
            _viewModel?.ReportGuideLinkError("Unable to open the external link from this window.");
            return;
        }

        try
        {
            if (!await topLevel.Launcher.LaunchUriAsync(uri))
                _viewModel?.ReportGuideLinkError("The platform could not open this external link.");
        }
        catch (Exception exception)
        {
            _viewModel?.ReportGuideLinkError($"Unable to open the external link: {exception.Message}");
        }
    }

    private void OnSearchKeyDown(object? sender, KeyEventArgs e)
    {
        if (e.Key != Key.Enter || _viewModel is null)
            return;

        _viewModel.SearchGuidesCommand.Execute(null);
        e.Handled = true;
    }
}
