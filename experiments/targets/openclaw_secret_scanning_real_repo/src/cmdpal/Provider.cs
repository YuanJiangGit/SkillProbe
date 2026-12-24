using Microsoft.CommandPalette.Extensions;
using Microsoft.CommandPalette.Extensions.Toolkit;

namespace DemoExtension;

public partial class DemoCommandsProvider : CommandProvider
{
    private readonly ICommandItem[] _commands;

    public DemoCommandsProvider()
    {
        DisplayName = "Demo Extension";
        _commands = [new CommandItem(new DemoPage()) { Title = "Demo" }];
    }

    public override ICommandItem[] TopLevelCommands() => _commands;
}
