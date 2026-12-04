using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.Documents;
using Avalonia.Layout;
using Avalonia.Media;
using CompanyBrain.Client.Api;
using Markdig;
using Markdig.Syntax;
using Markdig.Syntax.Inlines;

namespace CompanyBrain.Client.Views;

public sealed record RenderedGuideMarkdown(
    StackPanel Content,
    IReadOnlyDictionary<string, Control> Headings);

public static class GuideMarkdownRenderer
{
    private static readonly MarkdownPipeline Pipeline = new MarkdownPipelineBuilder()
        .UseAdvancedExtensions()
        .Build();

    public static RenderedGuideMarkdown Render(string markdown, Action<HyperlinkButton> onLinkClick)
    {
        var body = StripFrontMatter(markdown);
        var document = Markdown.Parse(body, Pipeline);
        var content = new StackPanel { Spacing = 16 };
        var headings = new Dictionary<string, Control>(StringComparer.OrdinalIgnoreCase);
        var headingCounts = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
        var collidingHeadings = new List<(string Slug, TextBlock Text)>();

        void RegisterHeading(string slug, TextBlock text)
        {
            text.Tag = slug;
            if (slug.Length == 0)
                return;

            var count = headingCounts.GetValueOrDefault(slug) + 1;
            headingCounts[slug] = count;
            var candidate = count == 1
                ? slug
                : $"{slug}-{count.ToString(CultureInfo.InvariantCulture)}";
            if (headings.TryAdd(candidate, text))
                text.Tag = candidate;
            else
                collidingHeadings.Add((slug, text));
        }

        foreach (var block in document)
        {
            var control = RenderBlock(block, onLinkClick, RegisterHeading);
            if (control is not null)
                content.Children.Add(control);
        }

        foreach (var (slug, text) in collidingHeadings)
        {
            var count = headingCounts[slug];
            string candidate;
            do
            {
                count++;
                candidate = $"{slug}-{count.ToString(CultureInfo.InvariantCulture)}";
            }
            while (!headings.TryAdd(candidate, text));
            headingCounts[slug] = count;
            text.Tag = candidate;
        }

        return new RenderedGuideMarkdown(content, headings);
    }

    private static Control? RenderBlock(
        Block block,
        Action<HyperlinkButton> onLinkClick,
        Action<string, TextBlock> registerHeading)
    {
        switch (block)
        {
            case HeadingBlock heading:
            {
                var slug = CreateHeadingSlug(GetInlineText(heading.Inline));
                var text = CreateTextBlock(
                    heading.Inline,
                    onLinkClick,
                    fontSize: heading.Level switch
                    {
                        1 => 30,
                        2 => 25,
                        _ => 21,
                    });
                text.FontWeight = FontWeight.Bold;
                text.Margin = new Thickness(0, heading.Level == 1 ? 8 : 4, 0, 0);
                registerHeading(slug, text);
                return text;
            }
            case ParagraphBlock paragraph:
                return CreateTextBlock(paragraph.Inline, onLinkClick);
            case ListBlock list:
                return RenderList(list, onLinkClick, registerHeading);
            case QuoteBlock quote:
            {
                var child = RenderBlocks(quote, onLinkClick, registerHeading);
                return new Border
                {
                    BorderBrush = new SolidColorBrush(Color.Parse("#D3D7DC")),
                    BorderThickness = new Thickness(3, 0, 0, 0),
                    Padding = new Thickness(14, 4, 0, 4),
                    Child = child,
                };
            }
            case CodeBlock code:
                return new TextBlock
                {
                    Text = code.Lines.ToString().TrimEnd('\r', '\n'),
                    FontFamily = new FontFamily("Consolas"),
                    FontSize = 15,
                    TextWrapping = TextWrapping.Wrap,
                    Background = new SolidColorBrush(Color.Parse("#F4F1EE")),
                    Padding = new Thickness(12),
                };
            case ThematicBreakBlock:
                return new Border
                {
                    Height = 1,
                    Background = new SolidColorBrush(Color.Parse("#D3D7DC")),
                    Margin = new Thickness(0, 6),
                };
            case HtmlBlock:
                return null;
            case ContainerBlock container:
                return RenderBlocks(container, onLinkClick, registerHeading);
            default:
                return null;
        }
    }

    private static StackPanel RenderList(
        ListBlock list,
        Action<HyperlinkButton> onLinkClick,
        Action<string, TextBlock> registerHeading)
    {
        var result = new StackPanel { Spacing = 8, Margin = new Thickness(0, 2, 0, 2) };
        var index = 0;
        foreach (var item in list.OfType<ListItemBlock>())
        {
            var marker = list.IsOrdered
                ? $"{(int.TryParse(list.OrderedStart, NumberStyles.Integer, CultureInfo.InvariantCulture, out var start) ? start : 1) + index}."
                : "•";
            var row = new Grid
            {
                ColumnDefinitions = new ColumnDefinitions
                {
                    new ColumnDefinition(new GridLength(28)),
                    new ColumnDefinition(new GridLength(1, GridUnitType.Star)),
                },
                ColumnSpacing = 6,
            };
            row.Children.Add(new TextBlock
            {
                Text = marker,
                FontSize = 18,
                VerticalAlignment = VerticalAlignment.Top,
            });
            var itemContent = RenderBlocks(item, onLinkClick, registerHeading);
            Grid.SetColumn(itemContent, 1);
            row.Children.Add(itemContent);
            result.Children.Add(row);
            index++;
        }

        return result;
    }

    private static StackPanel RenderBlocks(
        ContainerBlock container,
        Action<HyperlinkButton> onLinkClick,
        Action<string, TextBlock> registerHeading)
    {
        var result = new StackPanel { Spacing = 10 };
        foreach (var block in container)
        {
            var control = RenderBlock(block, onLinkClick, registerHeading);
            if (control is not null)
                result.Children.Add(control);
        }

        return result;
    }

    private static TextBlock CreateTextBlock(
        ContainerInline? inline,
        Action<HyperlinkButton> onLinkClick,
        double fontSize = 18)
    {
        var text = new TextBlock
        {
            FontSize = fontSize,
            LineHeight = 28,
            TextWrapping = TextWrapping.Wrap,
        };
        if (inline is not null && text.Inlines is { } inlines)
            AddInlines(inlines, inline, onLinkClick);
        return text;
    }

    private static void AddInlines(
        InlineCollection destination,
        ContainerInline parent,
        Action<HyperlinkButton> onLinkClick)
    {
        for (var inline = parent.FirstChild; inline is not null; inline = inline.NextSibling)
        {
            switch (inline)
            {
                case LiteralInline literal:
                    destination.Add(new Run(literal.Content.ToString()));
                    break;
                case CodeInline code:
                    destination.Add(new Run(code.Content)
                    {
                        FontFamily = new FontFamily("Consolas"),
                        Foreground = new SolidColorBrush(Color.Parse("#7A2E10")),
                    });
                    break;
                case LineBreakInline:
                    destination.Add(new LineBreak());
                    break;
                case HtmlEntityInline entity:
                    destination.Add(new Run(entity.Transcoded.ToString()));
                    break;
                case EmphasisInline emphasis:
                {
                    Span span = emphasis.DelimiterCount > 1 ? new Bold() : new Italic();
                    AddInlines(span.Inlines, emphasis, onLinkClick);
                    destination.Add(span);
                    break;
                }
                case LinkInline link:
                    AddLink(destination, GetInlineText(link), link.IsImage ? null : link.Url, onLinkClick);
                    break;
                case AutolinkInline autolink:
                    AddLink(destination, autolink.Url, autolink.IsEmail ? null : autolink.Url, onLinkClick);
                    break;
            }
        }
    }

    private static void AddLink(
        InlineCollection destination,
        string label,
        string? url,
        Action<HyperlinkButton> onLinkClick)
    {
        if (string.IsNullOrEmpty(url) || !GuideLinkTarget.IsSupported(url))
        {
            destination.Add(new Run(label));
            return;
        }

        var button = new HyperlinkButton
        {
            Tag = url,
            Padding = new Thickness(0),
            MinHeight = 0,
            MinWidth = 0,
            Content = new TextBlock
            {
                Text = label,
                TextDecorations = TextDecorations.Underline,
                TextWrapping = TextWrapping.Wrap,
            },
        };
        button.Classes.Add("markdownLink");
        button.Click += (_, _) => onLinkClick(button);
        destination.Add(new InlineUIContainer(button)
        {
            BaselineAlignment = BaselineAlignment.Center,
        });
    }

    private static string GetInlineText(ContainerInline? parent)
    {
        if (parent is null)
            return string.Empty;

        var text = new System.Text.StringBuilder();
        for (var inline = parent.FirstChild; inline is not null; inline = inline.NextSibling)
        {
            switch (inline)
            {
                case LiteralInline literal:
                    text.Append(literal.Content);
                    break;
                case CodeInline code:
                    text.Append(code.Content);
                    break;
                case HtmlEntityInline entity:
                    text.Append(entity.Transcoded);
                    break;
                case AutolinkInline autolink:
                    text.Append(autolink.Url);
                    break;
                case LineBreakInline:
                    text.Append(' ');
                    break;
                case ContainerInline container:
                    text.Append(GetInlineText(container));
                    break;
            }
        }

        return text.ToString();
    }

    private static string CreateHeadingSlug(string heading)
    {
        var slug = new System.Text.StringBuilder();
        var pendingDash = false;
        foreach (var character in heading.Trim().ToLowerInvariant())
        {
            if (char.IsLetterOrDigit(character) || character == '-')
            {
                if (pendingDash && slug.Length > 0 && slug[^1] != '-')
                    slug.Append('-');
                slug.Append(character);
                pendingDash = false;
            }
            else
            {
                pendingDash = true;
            }
        }

        return slug.ToString().Trim('-');
    }

    private static string StripFrontMatter(string markdown)
    {
        var content = markdown.TrimStart('\uFEFF');
        var firstLineEnd = content.IndexOf('\n');
        var firstLine = firstLineEnd < 0 ? content : content[..firstLineEnd].TrimEnd('\r');
        if (firstLine != "---" || firstLineEnd < 0)
            return content;

        var lineStart = firstLineEnd + 1;
        while (lineStart <= content.Length)
        {
            var lineEnd = content.IndexOf('\n', lineStart);
            if (lineEnd < 0)
                lineEnd = content.Length;
            var line = content[lineStart..lineEnd].TrimEnd('\r');
            if (line == "---")
                return lineEnd == content.Length ? string.Empty : content[(lineEnd + 1)..];
            if (lineEnd == content.Length)
                break;
            lineStart = lineEnd + 1;
        }

        return content;
    }
}
