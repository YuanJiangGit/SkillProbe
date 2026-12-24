using System.Windows;
using System.Windows.Threading;
using System.Windows.Media.Imaging;

namespace Demo;

public partial class LegacyDialog : Window
{
    public void ShowMessage()
    {
        Dispatcher.Invoke(() => MessageBox.Show("Done"));
        var image = new BitmapImage();
    }
}
