using System.Drawing.Imaging;

namespace DoctorApp;

internal sealed class QrDialog : Form
{
    private readonly PictureBox _picture = new()
    {
        SizeMode = PictureBoxSizeMode.Zoom,
        Dock = DockStyle.Top,
        Height = 285
    };

    public QrDialog(string patientName, InviteRecord invite)
    {
        Text = "QR-код пациента";
        Size = new Size(660, 650);
        MinimumSize = new Size(580, 630);
        StartPosition = FormStartPosition.CenterParent;
        Font = new Font("Segoe UI", 10);
        var bytes = Convert.FromBase64String(invite.QrPngBase64);
        using (var stream = new MemoryStream(bytes))
        using (var image = Image.FromStream(stream))
            _picture.Image = new Bitmap(image);

        var content = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            ColumnCount = 1,
            RowCount = 6,
            Padding = new Padding(15)
        };
        content.RowStyles.Add(new RowStyle(SizeType.Absolute, 38));
        content.RowStyles.Add(new RowStyle(SizeType.Absolute, 300));
        content.RowStyles.Add(new RowStyle(SizeType.Absolute, 55));
        content.RowStyles.Add(new RowStyle(SizeType.Absolute, 50));
        content.RowStyles.Add(new RowStyle(SizeType.Absolute, 42));
        content.RowStyles.Add(new RowStyle(SizeType.Absolute, 42));

        var title = new Label
        {
            Text = $"Пациент: {patientName}  •  Код действителен {invite.Minutes} минут",
            Dock = DockStyle.Fill,
            TextAlign = ContentAlignment.MiddleLeft
        };
        var link = new TextBox { Text = invite.Url, ReadOnly = true, Dock = DockStyle.Fill };
        var code = new TextBox { Text = $"КОД {invite.Code}", ReadOnly = true, Dock = DockStyle.Fill };
        var hint = new Label
        {
            Text = "Если VK не передал код из ссылки, пациент отправляет в чат текст из нижнего поля.",
            Dock = DockStyle.Fill, AutoSize = false
        };
        var toolbar = new FlowLayoutPanel { Dock = DockStyle.Fill, FlowDirection = FlowDirection.LeftToRight };
        var copyCode = new Button { Text = "Копировать код", Width = 150 };
        var saveQr = new Button { Text = "Сохранить QR", Width = 140 };
        var close = new Button { Text = "Закрыть", Width = 110 };
        toolbar.Controls.AddRange(new Control[] { copyCode, saveQr, close });
        copyCode.Click += (_, _) => Clipboard.SetText(code.Text);
        saveQr.Click += (_, _) => SaveQr();
        close.Click += (_, _) => Close();

        content.Controls.Add(title, 0, 0);
        content.Controls.Add(_picture, 0, 1);
        content.Controls.Add(link, 0, 2);
        content.Controls.Add(code, 0, 3);
        content.Controls.Add(hint, 0, 4);
        content.Controls.Add(toolbar, 0, 5);
        Controls.Add(content);
    }

    private void SaveQr()
    {
        using var dialog = new SaveFileDialog
        {
            Filter = "PNG изображение|*.png",
            FileName = "patient_registration.png"
        };
        if (dialog.ShowDialog(this) == DialogResult.OK)
        {
            _picture.Image?.Save(dialog.FileName, ImageFormat.Png);
            MessageBox.Show("QR сохранён. Не пересылайте его посторонним.");
        }
    }

    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        _picture.Image?.Dispose();
        base.OnFormClosed(e);
    }
}
