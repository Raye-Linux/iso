namespace __NAME__;

public sealed class MainForm : Form
{
    public MainForm()
    {
        Text = "__NAME__";
        ClientSize = new Size(420, 160);
        var label = new Label { Text = "Hello from WinForms", AutoSize = true, Left = 20, Top = 20 };
        var button = new Button { Text = "Click me", Left = 20, Top = 60 };
        var clicks = 0;
        button.Click += (_, _) => label.Text = $"Clicked {++clicks} time(s)";
        Controls.Add(label);
        Controls.Add(button);
    }
}
