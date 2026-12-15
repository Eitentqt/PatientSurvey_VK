using System.Drawing;
using System.Text;

namespace DoctorApp;

public sealed class MainForm : Form
{
    private ApiClient? _api;
    private readonly TextBox _address = new() { Text = "http://127.0.0.1:8000", Width = 205 };
    private readonly TextBox _key = new() { Width = 245, UseSystemPasswordChar = true };
    private readonly Label _connection = new() { Text = "Не подключено", AutoSize = true, ForeColor = Color.DarkRed, Padding = new Padding(8, 8, 0, 0) };

    private readonly TabControl _tabs = new() { Dock = DockStyle.Fill };
    private readonly DataGridView _patientsGrid = MakeGrid();
    private readonly DataGridView _pendingGrid = MakeGrid();
    private readonly DataGridView _surveysGrid = MakeGrid();
    private readonly TextBox _medicalDetails = new()
    {
        Dock = DockStyle.Bottom, Height = 225, ReadOnly = true, Multiline = true,
        ScrollBars = ScrollBars.Vertical, WordWrap = true, Font = new Font("Segoe UI", 10)
    };
    private readonly TextBox _fullName = new() { Width = 270 };
    private readonly Label _dailySummary = new() { AutoSize = true, Text = "", Padding = new Padding(12, 8, 0, 0) };
    private readonly ComboBox _patientChoice = new() { Width = 330, DropDownStyle = ComboBoxStyle.DropDownList };
    private readonly DateTimePicker _dateChoice = new() { Width = 140, Format = DateTimePickerFormat.Short };
    private readonly CheckBox _showHistory = new() { AutoSize = true, Text = "Все даты" };
    private readonly Label _surveyStatus = new() { AutoSize = true, Text = "Выберите пациента", Padding = new Padding(10, 8, 0, 0) };
    private List<PatientRecord> _patients = new();

    public MainForm()
    {
        Text = "Ежедневные опросы — приложение врача (тестовая версия)";
        Size = new Size(1340, 760);
        MinimumSize = new Size(1080, 640);
        StartPosition = FormStartPosition.CenterScreen;
        Font = new Font("Segoe UI", 10);
        BuildLayout();
    }

    private static DataGridView MakeGrid() => new()
    {
        Dock = DockStyle.Fill,
        ReadOnly = true,
        AutoGenerateColumns = false,
        AllowUserToAddRows = false,
        AllowUserToDeleteRows = false,
        MultiSelect = false,
        SelectionMode = DataGridViewSelectionMode.FullRowSelect,
        RowHeadersVisible = false,
        AutoSizeColumnsMode = DataGridViewAutoSizeColumnsMode.Fill,
        BackgroundColor = Color.White,
        BorderStyle = BorderStyle.FixedSingle
    };

    private static void Column(DataGridView grid, string title, string property, float weight = 1)
    {
        grid.Columns.Add(new DataGridViewTextBoxColumn
        {
            HeaderText = title,
            DataPropertyName = property,
            FillWeight = weight,
            SortMode = DataGridViewColumnSortMode.NotSortable
        });
    }

    private static Button Btn(string label, int width = 145) => new()
    {
        Text = label,
        Width = width,
        Height = 35,
        Margin = new Padding(6, 4, 3, 4)
    };

    private static FlowLayoutPanel Toolbar() => new()
    {
        Dock = DockStyle.Top,
        Height = 55,
        Padding = new Padding(10, 7, 0, 0),
        WrapContents = false,
        AutoScroll = true
    };

    private static Label Txt(string text) => new()
    {
        Text = text,
        AutoSize = true,
        Padding = new Padding(6, 9, 0, 0)
    };

    private void BuildLayout()
    {
        var connectionBar = Toolbar();
        connectionBar.Height = 62;
        connectionBar.Controls.Add(Txt("Адрес API:"));
        connectionBar.Controls.Add(_address);
        connectionBar.Controls.Add(Txt("Ключ доступа:"));
        connectionBar.Controls.Add(_key);
        var connectBtn = Btn("Подключиться", 150);
        connectionBar.Controls.Add(connectBtn);
        connectionBar.Controls.Add(_connection);
        connectBtn.Click += async (_, _) => await Safe(ConnectAsync);
        Controls.Add(_tabs);
        Controls.Add(connectionBar);

        BuildPatientsTab();
        BuildPendingTab();
        BuildSurveysTab();
    }

    private void BuildPatientsTab()
    {
        var page = new TabPage("Пациенты");
        var tools = Toolbar();
        tools.Controls.Add(Txt("ФИО:"));
        tools.Controls.Add(_fullName);
        var add = Btn("Добавить пациента", 170);
        var qr = Btn("Создать QR-код", 160);
        var results = Btn("Открыть результаты", 180);
        var refresh = Btn("Обновить", 115);
        tools.Controls.AddRange(new Control[] { add, qr, results, refresh, _dailySummary });
        page.Controls.Add(_patientsGrid);
        page.Controls.Add(tools);
        _tabs.TabPages.Add(page);

        Column(_patientsGrid, "№", nameof(PatientRecord.Id), 30);
        Column(_patientsGrid, "ФИО пациента", nameof(PatientRecord.FullName), 160);
        Column(_patientsGrid, "VK ID", nameof(PatientRecord.VkUserId), 75);
        Column(_patientsGrid, "Сегодня", nameof(PatientRecord.TodayStatus), 65);
        Column(_patientsGrid, "Напоминания", nameof(PatientRecord.RemindersDisplay), 70);
        Column(_patientsGrid, "Последний опрос", nameof(PatientRecord.LastSurveyDisplay), 100);

        add.Click += async (_, _) => await Safe(AddPatientAsync);
        qr.Click += async (_, _) => await Safe(ShowInviteAsync);
        results.Click += async (_, _) => await Safe(OpenResultsAsync);
        refresh.Click += async (_, _) => await Safe(LoadPatientsAsync);
    }

    private void BuildPendingTab()
    {
        var page = new TabPage("Подключение VK");
        var tools = Toolbar();
        var reload = Btn("Обновить заявки", 165);
        var approve = Btn("Подтвердить привязку", 210);
        tools.Controls.AddRange(new Control[] { reload, approve, Txt("Подтверждать только после проверки личности пациента") });
        page.Controls.Add(_pendingGrid);
        page.Controls.Add(tools);
        _tabs.TabPages.Add(page);

        Column(_pendingGrid, "Заявка №", nameof(RegistrationRecord.RequestId), 45);
        Column(_pendingGrid, "Пациент", nameof(RegistrationRecord.FullName), 150);
        Column(_pendingGrid, "VK ID", nameof(RegistrationRecord.VkUserId), 80);
        Column(_pendingGrid, "Истекает", nameof(RegistrationRecord.ExpiresAt), 125);
        Column(_pendingGrid, "Просрочена", nameof(RegistrationRecord.IsExpired), 65);
        reload.Click += async (_, _) => await Safe(LoadPendingAsync);
        approve.Click += async (_, _) => await Safe(ConfirmAsync);
    }

    private void BuildSurveysTab()
    {
        var page = new TabPage("Результаты опросов");
        var tools = Toolbar();
        tools.Controls.Add(Txt("Пациент:"));
        tools.Controls.Add(_patientChoice);
        tools.Controls.Add(Txt("Дата:"));
        tools.Controls.Add(_dateChoice);
        tools.Controls.Add(_showHistory);
        var refresh = Btn("Обновить", 125);
        tools.Controls.Add(refresh);

        var statusBar = new Panel { Dock = DockStyle.Top, Height = 44 };
        statusBar.Controls.Add(_surveyStatus);
        page.Controls.Add(_surveysGrid);
        page.Controls.Add(_medicalDetails);
        page.Controls.Add(statusBar);
        page.Controls.Add(tools);
        _tabs.TabPages.Add(page);

        Column(_surveysGrid, "Дата", nameof(MedicalSurveyRecord.SurveyDate), 85);
        Column(_surveysGrid, "Последнее действие", nameof(MedicalSurveyRecord.TimeDisplay), 115);
        Column(_surveysGrid, "Статус", nameof(MedicalSurveyRecord.StatusDisplay), 75);
        Column(_surveysGrid, "Срочно врачу", nameof(MedicalSurveyRecord.UrgentDisplay), 85);
        Column(_surveysGrid, "Выявленные симптомы", nameof(MedicalSurveyRecord.SymptomSummary), 325);
        Column(_surveysGrid, "Ответов", nameof(MedicalSurveyRecord.AnswerCount), 45);
        // Список симптомов может быть длинным: переносим текст в ячейках
        // и автоматически увеличиваем высоту строки, не скрывая ответы пациента.
        _surveysGrid.DefaultCellStyle.WrapMode = DataGridViewTriState.True;
        _surveysGrid.AutoSizeRowsMode = DataGridViewAutoSizeRowsMode.AllCells;
        _surveysGrid.Columns[4].MinimumWidth = 255;
        _surveysGrid.SelectionChanged += (_, _) => ShowMedicalDetails();
        _patientChoice.SelectedIndexChanged += async (_, _) => await Safe(LoadSurveysAsync);
        _dateChoice.ValueChanged += async (_, _) => await Safe(LoadSurveysAsync);
        _showHistory.CheckedChanged += async (_, _) => await Safe(LoadSurveysAsync);
        refresh.Click += async (_, _) => await Safe(LoadSurveysAsync);
    }

    private PatientRecord? SelectedPatient() =>
        _patientsGrid.CurrentRow?.DataBoundItem as PatientRecord;

    private async Task ConnectAsync()
    {
        var candidate = new ApiClient(_address.Text, _key.Text);
        try
        {
            await candidate.GetPatients(); // Проверяем наличие сервера и ключ администратора.
        }
        catch
        {
            candidate.Dispose();
            throw;
        }
        _api?.Dispose();
        _api = candidate;
        _connection.Text = "Подключено к локальному серверу";
        _connection.ForeColor = Color.DarkGreen;
        await LoadPatientsAsync();
        await LoadPendingAsync();
        _tabs.SelectedIndex = 0;
    }

    private async Task AddPatientAsync()
    {
        if (_api is null) { NeedConnection(); return; }
        if (string.IsNullOrWhiteSpace(_fullName.Text))
        {
            MessageBox.Show("Введите вымышленное ФИО.");
            return;
        }
        var result = await _api.CreatePatient(_fullName.Text.Trim());
        _fullName.Clear();
        await LoadPatientsAsync();
        MessageBox.Show($"Тестовый пациент создан. Номер: {result.Id}");
    }

    private async Task LoadPatientsAsync()
    {
        if (_api is null) { NeedConnection(); return; }
        var priorId = (_patientChoice.SelectedItem as PatientRecord)?.Id;
        _patients = await _api.GetPatients();
        _dailySummary.Text = $"Пройдено: {_patients.Count(p => p.TodayStatus == "Пройден")} | " +
                             $"Срочно врачу: {_patients.Count(p => p.UrgentToday)} | " +
                             $"В процессе: {_patients.Count(p => p.TodayStatus == "В процессе")} | " +
                             $"Нет ответа: {_patients.Count(p => p.TodayStatus == "Нет ответа")}";
        _patientsGrid.DataSource = null;
        _patientsGrid.DataSource = _patients;
        _patientChoice.DataSource = null;
        _patientChoice.DataSource = _patients.ToList();
        _patientChoice.DisplayMember = nameof(PatientRecord.FullName);
        if (priorId.HasValue)
        {
            var selected = _patients.FirstOrDefault(p => p.Id == priorId.Value);
            if (selected is not null)
                _patientChoice.SelectedItem = _patientChoice.Items.Cast<PatientRecord>().First(p => p.Id == selected.Id);
        }
    }

    private async Task ShowInviteAsync()
    {
        if (_api is null) { NeedConnection(); return; }
        var patient = SelectedPatient();
        if (patient is null) { MessageBox.Show("Выберите пациента в таблице."); return; }
        if (patient.VkUserId is not null)
        {
            MessageBox.Show("Этот пациент уже привязан к VK.");
            return;
        }
        var invite = await _api.CreateInvite(patient.Id);
        using var dialog = new QrDialog(patient.FullName, invite);
        dialog.ShowDialog(this);
    }

    private async Task LoadPendingAsync()
    {
        if (_api is null) { NeedConnection(); return; }
        var list = await _api.GetPending();
        _pendingGrid.DataSource = null;
        _pendingGrid.DataSource = list;
    }

    private async Task ConfirmAsync()
    {
        if (_api is null) { NeedConnection(); return; }
        var request = _pendingGrid.CurrentRow?.DataBoundItem as RegistrationRecord;
        if (request is null) { MessageBox.Show("Выберите заявку."); return; }
        if (request.IsExpired) { MessageBox.Show("Код просрочен. Создайте новый QR-код."); return; }
        var answer = MessageBox.Show(
            $"Вы проверили личность пациента ВНЕ ВКонтакте?\n\n" +
            $"Пациент: {request.FullName}\nVK ID: {request.VkUserId}\n\nПодтвердить привязку?",
            "Подтверждение личности", MessageBoxButtons.YesNo, MessageBoxIcon.Warning);
        if (answer != DialogResult.Yes) return;
        await _api.Confirm(request.RequestId);
        MessageBox.Show("Аккаунт привязан к пациенту.");
        await LoadPendingAsync();
        await LoadPatientsAsync();
    }

    private async Task OpenResultsAsync()
    {
        if (_api is null) { NeedConnection(); return; }
        var patient = SelectedPatient();
        if (patient is null) { MessageBox.Show("Выберите пациента."); return; }
        _tabs.SelectedIndex = 2;
        var item = _patientChoice.Items.Cast<PatientRecord>().FirstOrDefault(p => p.Id == patient.Id);
        if (item is not null)
            _patientChoice.SelectedItem = item;
        await LoadSurveysAsync();
    }

    private async Task LoadSurveysAsync()
    {
        if (_api is null) return;
        if (_patientChoice.SelectedItem is not PatientRecord patient) return;
        var rows = await _api.GetMedicalSurveys(patient.Id);
        if (!_showHistory.Checked)
            rows = rows.Where(r => r.SurveyDate == _dateChoice.Value.ToString("yyyy-MM-dd")).ToList();
        _surveysGrid.DataSource = null;
        _surveysGrid.DataSource = rows;
        var period = _showHistory.Checked ? "за всё время" : $"за {_dateChoice.Value:dd.MM.yyyy}";
        _surveyStatus.Text = $"{patient.FullName} — {period}: {rows.Count} записей; срочных: {rows.Count(r => r.Urgent)}";
        ShowMedicalDetails();
    }

    private void ShowMedicalDetails()
    {
        if (_surveysGrid.CurrentRow?.DataBoundItem is not MedicalSurveyRecord survey)
        {
            _medicalDetails.Text = "Выберите опрос в таблице для просмотра всех ответов.";
            return;
        }
        var text = new StringBuilder();
        text.AppendLine($"Дата: {survey.SurveyDate}    Статус: {survey.StatusDisplay}");
        text.AppendLine($"Выявленные симптомы: {survey.SymptomSummary}");
        if (survey.Urgent)
        {
            text.AppendLine("ВНИМАНИЕ: ЕСТЬ ПРИЗНАКИ, ТРЕБУЮЩИЕ СРОЧНОГО ОБРАЩЕНИЯ К ВРАЧУ");
            foreach (var alert in survey.Alerts)
                text.AppendLine("  • " + alert.Description);
            text.AppendLine("Сообщение пациенту не означает, что врач получил отдельное уведомление.");
        }
        text.AppendLine();
        foreach (var answer in survey.AnswerItems)
            text.AppendLine($"{answer.Question}\n    Ответ: {answer.Answer}\n");
        _medicalDetails.Text = text.ToString();
    }

    private void NeedConnection() => MessageBox.Show("Сначала укажите ключ доступа и нажмите «Подключиться».");

    private static async Task Safe(Func<Task> action)
    {
        try { await action(); }
        catch (Exception ex)
        {
            MessageBox.Show(ex.Message, "Ошибка", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        _api?.Dispose();
        base.OnFormClosed(e);
    }

}
