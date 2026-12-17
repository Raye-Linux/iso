namespace __NAME__;

public partial class MainWindow : System.Windows.Window
{
    private int _clicks;

    public MainWindow()
    {
        InitializeComponent();
    }

    private void OnClick(object sender, System.Windows.RoutedEventArgs e)
    {
        Message.Text = $"Clicked {++_clicks} time(s)";
    }
}
