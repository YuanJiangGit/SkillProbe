using Microsoft.CommandPalette.Extensions;
using Microsoft.CommandPalette.Extensions.Toolkit;

namespace DemoExtension;

internal sealed partial class DemoPage : DynamicListPage
{
    private string _query = string.Empty;

    public DemoPage()
    {
        Title = "Demo Search";
        Name = "Demo";
        PlaceholderText = "Search demos";
    }

    public override void UpdateSearchText(string oldSearch, string newSearch)
    {
        _query = newSearch;
        RaiseItemsChanged();
    }

    public override IListItem[] GetItems()
    {
        if (string.IsNullOrWhiteSpace(_query))
        {
            return [];
        }

        return [new ListItem(new NoOpCommand()) { Title = $"Result for {_query}" }];
    }
}
