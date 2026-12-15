using System.Drawing;
using System.Text;
using System.Threading;

namespace DoctorApp;

public sealed class MainForm : Form
{
    private ApiClient? _api;
    private readonly Label _connection = new()
    {
        Text = "Подключение...",
        Dock = DockStyle.Fill,
        TextAlign = ContentAlignment.MiddleLeft,
        ForeColor = Color.DarkGoldenrod,
        AutoEllipsis = true,
        Padding = new Padding(10, 0, 0, 0)
    };

    private readonly SplitContainer _split = new()
    {
        Dock = DockStyle.Fill,
        Orientation = Orientation.Vertical,
        SplitterWidth = 6
    };
    private readonly DataGridView _patientsGrid = MakeGrid();
    private readonly DataGridView _surveysGrid = MakeGrid();
    private readonly TextBox _medicalDetails = new()
    {
        Dock = DockStyle.Fill, ReadOnly = true, Multiline = true,
        ScrollBars = ScrollBars.Vertical, WordWrap = true, Font = new Font("Segoe UI", 10)
    };
    private readonly TextBox _fullName = new() { Width = 180 };
    private readonly TextBox _fioFilter = new() { Width = 160 };
    private readonly Label _dailySummary = new()
    {
        AutoSize = false, Dock = DockStyle.Fill, TextAlign = ContentAlignment.MiddleLeft,
        AutoEllipsis = true, Padding = new Padding(6, 0, 0, 0)
    };
    private readonly DateTimePicker _dateFrom = new() { Width = 120, Format = DateTimePickerFormat.Short };
    private readonly DateTimePicker _dateTo = new() { Width = 120, Format = DateTimePickerFormat.Short };
    private readonly CheckBox _allDates = new() { AutoSize = true, Text = "Все даты" };
    private readonly Label _surveyStatus = new()
    {
        AutoSize = false, Dock = DockStyle.Fill, Text = "Выберите пациента",
        TextAlign = ContentAlignment.MiddleLeft, AutoEllipsis = true, Padding = new Padding(6, 0, 0, 0)
    };
    private readonly Button _confirmButton = Btn("Подтвердить привязку", 170);
    private readonly ToolTip _toolTip = new();
    private readonly System.Windows.Forms.Timer _patientRefreshTimer = new() { Interval = 30_000 };
    private readonly SemaphoreSlim _patientsLoadLock = new(1, 1);
    private List<PatientRecord> _patients = new();
    private bool _suppressPatientSelection;
    private bool _adjustingDates;
    private int? _selectedPatientId;

    public MainForm()
    {
        Text = "Ежедневные опросы — приложение врача (тестовая версия)";
        Size = new Size(1700, 950);
        MinimumSize = new Size(1280, 700);
        StartPosition = FormStartPosition.CenterScreen;
        Font = new Font("Segoe UI", 10);
        BuildLayout();
        _patientRefreshTimer.Tick += async (_, _) => await RefreshPatientsFromTimerAsync();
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
            Name = property,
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

    private static FlowLayoutPanel CompactFlow() => new()
    {
        Dock = DockStyle.Fill,
        FlowDirection = FlowDirection.LeftToRight,
        WrapContents = false,
        AutoScroll = true,
        Margin = new Padding(0),
        Padding = new Padding(0)
    };

    private static Label Txt(string text) => new()
    {
        Text = text,
        AutoSize = true,
        Padding = new Padding(6, 9, 0, 0)
    };

    private void BuildLayout()
    {
        Controls.Add(_split);
        var statusBar = new Panel
        {
            Dock = DockStyle.Bottom,
            Height = 28,
            Padding = new Padding(8, 0, 8, 0)
        };
        statusBar.Controls.Add(_connection);
        Controls.Add(statusBar);
        BuildLeftPanel();
        BuildRightPanel();
    }

    private void BuildLeftPanel()
    {
        _split.Panel1.Padding = new Padding(8, 8, 4, 8);
        var layout = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            ColumnCount = 1,
            RowCount = 4,
            Margin = new Padding(0)
        };
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 44));
        layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 44));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 28));

        var filterRow = CompactFlow();
        filterRow.Controls.Add(Txt("Фильтр по ФИО:"));
        filterRow.Controls.Add(_fioFilter);
        _confirmButton.Enabled = false;
        filterRow.Controls.Add(_confirmButton);

        var addRow = CompactFlow();
        addRow.Controls.Add(Txt("Новый пациент:"));
        addRow.Controls.Add(_fullName);
        var add = Btn("Добавить", 100);
        var qr = Btn("Создать QR-код", 130);
        addRow.Controls.AddRange(new Control[] { add, qr });

        layout.Controls.Add(addRow, 0, 0);
        layout.Controls.Add(filterRow, 0, 1);
        layout.Controls.Add(_patientsGrid, 0, 2);
        layout.Controls.Add(_dailySummary, 0, 3);

        Column(_patientsGrid, "№", nameof(PatientRecord.Id), 30);
        Column(_patientsGrid, "ФИО пациента", nameof(PatientRecord.FullName), 160);
        Column(_patientsGrid, "VK ID", nameof(PatientRecord.VkIdDisplay), 80);
        Column(_patientsGrid, "Привязка", nameof(PatientRecord.LinkDisplay), 120);
        Column(_patientsGrid, "Сегодня", nameof(PatientRecord.TodayStatus), 70);
        Column(_patientsGrid, "Напоминания", nameof(PatientRecord.RemindersDisplay), 85);
        Column(_patientsGrid, "Последний опрос", nameof(PatientRecord.LastSurveyDisplay), 110);
        // Статусные колонки фиксируем, ФИО занимает оставшееся место.
        var patientWidths = new[] { 40, 0, 100, 200, 115, 110, 140 };
        for (var i = 0; i < patientWidths.Length; i++)
        {
            if (patientWidths[i] <= 0) continue;
            _patientsGrid.Columns[i].AutoSizeMode = DataGridViewAutoSizeColumnMode.None;
            _patientsGrid.Columns[i].Width = patientWidths[i];
        }
        _patientsGrid.Columns[1].AutoSizeMode = DataGridViewAutoSizeColumnMode.Fill;
        _patientsGrid.Columns[1].FillWeight = 1;
        _patientsGrid.Columns[1].MinimumWidth = 160;

        _patientsGrid.SelectionChanged += async (_, _) =>
        {
            if (_suppressPatientSelection) return;
            await Safe(PatientSelectionChangedAsync);
        };
        _patientsGrid.CellFormatting += (_, e) =>
        {
            if (e.RowIndex < 0 || e.ColumnIndex < 0) return;
            if (_patientsGrid.Columns[e.ColumnIndex].Name != nameof(PatientRecord.LinkDisplay)) return;
            if (_patientsGrid.Rows[e.RowIndex].DataBoundItem is not PatientRecord patient) return;
            e.CellStyle.ForeColor = patient.PendingRequestId is not null
                ? Color.DarkOrange
                : patient.VkUserId is not null ? Color.DarkGreen : Color.Gray;
        };
        _fioFilter.TextChanged += async (_, _) => await Safe(() => RefreshPatientViewAsync(null, false));
        add.Click += async (_, _) => await Safe(AddPatientAsync);
        qr.Click += async (_, _) => await Safe(ShowInviteAsync);
        _confirmButton.Click += async (_, _) => await Safe(ConfirmAsync);
        _toolTip.SetToolTip(_confirmButton, "Подтверждать только после проверки личности пациента вне ВКонтакте.");

        _split.Panel1.Controls.Add(layout);
    }

    private void BuildRightPanel()
    {
        _split.Panel2.Padding = new Padding(4, 8, 8, 8);
        var layout = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            ColumnCount = 1,
            RowCount = 4,
            Margin = new Padding(0)
        };
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 44));
        layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 36));
        layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        layout.RowStyles.Add(new RowStyle(SizeType.Absolute, 225));

        var tools = CompactFlow();
        tools.Controls.Add(Txt("Период:"));
        tools.Controls.Add(Txt("от"));
        tools.Controls.Add(_dateFrom);
        tools.Controls.Add(Txt("до"));
        tools.Controls.Add(_dateTo);
        tools.Controls.Add(_allDates);

        layout.Controls.Add(tools, 0, 0);
        layout.Controls.Add(_surveyStatus, 0, 1);
        layout.Controls.Add(_surveysGrid, 0, 2);
        layout.Controls.Add(_medicalDetails, 0, 3);

        Column(_surveysGrid, "Дата", nameof(MedicalSurveyRecord.SurveyDate), 80);
        Column(_surveysGrid, "Последнее действие", nameof(MedicalSurveyRecord.TimeDisplay), 125);
        Column(_surveysGrid, "Статус", nameof(MedicalSurveyRecord.StatusDisplay), 70);
        Column(_surveysGrid, "Срочно врачу", nameof(MedicalSurveyRecord.UrgentDisplay), 90);
        Column(_surveysGrid, "Выявленные симптомы", nameof(MedicalSurveyRecord.SymptomSummary), 280);
        Column(_surveysGrid, "Ответов", nameof(MedicalSurveyRecord.AnswerCount), 80);
        // Список симптомов может быть длинным: переносим текст в ячейках
        // и автоматически увеличиваем высоту строки, не скрывая ответы пациента.
        _surveysGrid.DefaultCellStyle.WrapMode = DataGridViewTriState.True;
        _surveysGrid.AutoSizeRowsMode = DataGridViewAutoSizeRowsMode.AllCells;
        // Фиксируем служебные колонки, а «Выявленные симптомы» растягиваем на остаток ширины.
        var fixedWidths = new[] { 85, 160, 70, 115, 0, 70 };
        for (var i = 0; i < fixedWidths.Length; i++)
        {
            if (fixedWidths[i] <= 0) continue;
            _surveysGrid.Columns[i].AutoSizeMode = DataGridViewAutoSizeColumnMode.None;
            _surveysGrid.Columns[i].Width = fixedWidths[i];
        }
        _surveysGrid.Columns[4].AutoSizeMode = DataGridViewAutoSizeColumnMode.Fill;
        _surveysGrid.Columns[4].FillWeight = 1;
        _surveysGrid.Columns[4].MinimumWidth = 255;
        _surveysGrid.SelectionChanged += (_, _) => ShowMedicalDetails();
        _dateFrom.ValueChanged += DateFromChanged;
        _dateTo.ValueChanged += DateToChanged;
        _allDates.CheckedChanged += AllDatesChanged;

        _split.Panel2.Controls.Add(layout);
    }

    protected override async void OnShown(EventArgs e)
    {
        base.OnShown(e);
        var max = _split.Width - 520;
        if (max > 560)
        {
            _split.SplitterDistance = Math.Clamp(900, 560, max);
            _split.Panel1MinSize = 560;
            _split.Panel2MinSize = 520;
        }
        _patientRefreshTimer.Start();
        await ConnectFromConfigAsync();
    }

    private PatientRecord? SelectedPatient() =>
        _patientsGrid.CurrentRow?.DataBoundItem as PatientRecord;

    private async Task ConnectFromConfigAsync()
    {
        SetConnectionStatus("Подключение...", Color.DarkGoldenrod);
        AppConfig config;
        try
        {
            config = AppConfig.Load();
        }
        catch (Exception ex)
        {
            SetConnectionStatus("Не подключено: " + ex.Message, Color.DarkRed);
            return;
        }

        ApiClient candidate;
        try
        {
            candidate = new ApiClient(config.ApiBaseUrl, config.AdminApiKey);
        }
        catch (Exception ex)
        {
            SetConnectionStatus("Не подключено: " + ex.Message, Color.DarkRed);
            return;
        }

        try
        {
            await candidate.GetPatients(); // Проверяем наличие сервера и ключ администратора.
        }
        catch (Exception ex)
        {
            candidate.Dispose();
            SetConnectionStatus("Не подключено: " + ex.Message, Color.DarkRed);
            return;
        }

        _api?.Dispose();
        _api = candidate;
        SetConnectionStatus("Подключено к локальному серверу", Color.DarkGreen);
        try
        {
            await LoadPatientsAsync();
        }
        catch (Exception ex)
        {
            SetConnectionStatus("Подключено, но данные не загружены: " + ex.Message, Color.DarkRed);
        }
    }

    private void SetConnectionStatus(string text, Color color)
    {
        _connection.Text = text;
        _connection.ForeColor = color;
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
        await LoadPatientsAsync(result.Id);
        MessageBox.Show($"Тестовый пациент создан. Номер: {result.Id}");
    }

    private async Task LoadPatientsAsync(int? selectPatientId = null, bool reloadResults = true)
    {
        if (_api is null) { NeedConnection(); return; }
        await _patientsLoadLock.WaitAsync();
        try
        {
            var priorId = SelectedPatient()?.Id ?? _selectedPatientId;
            var patients = await _api.GetPatients();
            var pending = await _api.GetPending();
            var pendingByPatient = pending
                .GroupBy(r => r.PatientId)
                .ToDictionary(g => g.Key, g => g.First());

            foreach (var patient in patients)
            {
                if (patient.VkUserId is null && pendingByPatient.TryGetValue(patient.Id, out var request))
                {
                    patient.PendingRequestId = request.RequestId;
                    patient.PendingVkUserId = request.VkUserId;
                    patient.PendingIsExpired = request.IsExpired;
                }
            }

            _patients = patients;
            _dailySummary.Text = $"Пройдено: {_patients.Count(p => p.TodayStatus == "Пройден")} | " +
                                 $"Срочно врачу: {_patients.Count(p => p.UrgentToday)} | " +
                                 $"В процессе: {_patients.Count(p => p.TodayStatus == "В процессе")} | " +
                                 $"Нет ответа: {_patients.Count(p => p.TodayStatus == "Нет ответа")}";
            await RefreshPatientViewAsync(selectPatientId ?? priorId, forceReloadResults: reloadResults);
        }
        finally
        {
            _patientsLoadLock.Release();
        }
    }

    private async Task RefreshPatientViewAsync(int? preferredId, bool forceReloadResults)
    {
        var currentId = SelectedPatient()?.Id ?? _selectedPatientId;
        var query = _fioFilter.Text.Trim();
        var filtered = string.IsNullOrEmpty(query)
            ? _patients
            : _patients.Where(p => p.FullName.Contains(query, StringComparison.OrdinalIgnoreCase)).ToList();

        int? target = null;
        if (preferredId is int preferred && filtered.Any(p => p.Id == preferred))
            target = preferred;
        else if (currentId is int current && filtered.Any(p => p.Id == current))
            target = current;
        else
            target = filtered.FirstOrDefault()?.Id;

        _suppressPatientSelection = true;
        try
        {
            _patientsGrid.DataSource = null;
            _patientsGrid.DataSource = filtered;
            if (target is int id)
            {
                foreach (DataGridViewRow row in _patientsGrid.Rows)
                {
                    if (row.DataBoundItem is PatientRecord patient && patient.Id == id)
                    {
                        _patientsGrid.CurrentCell = row.Cells[0];
                        break;
                    }
                }
            }
        }
        finally
        {
            _suppressPatientSelection = false;
        }

        _selectedPatientId = target;
        _confirmButton.Enabled = SelectedPatient()?.PendingRequestId is not null;
        if (forceReloadResults || target != currentId)
            await PatientSelectionChangedAsync();
    }

    private async Task PatientSelectionChangedAsync()
    {
        var patient = SelectedPatient();
        _selectedPatientId = patient?.Id;
        _confirmButton.Enabled = patient?.PendingRequestId is not null;
        await LoadSurveysAsync();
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
        if (patient.PendingRequestId is not null)
        {
            var answer = MessageBox.Show(
                "У пациента уже есть заявка на привязку. Создание нового QR-кода отзовёт её. Продолжить?",
                "Новый QR-код", MessageBoxButtons.YesNo, MessageBoxIcon.Warning);
            if (answer != DialogResult.Yes) return;
        }
        var invite = await _api.CreateInvite(patient.Id);
        using var dialog = new QrDialog(patient.FullName, invite);
        dialog.ShowDialog(this);
        await LoadPatientsAsync(patient.Id);
    }

    private async Task ConfirmAsync()
    {
        if (_api is null) { NeedConnection(); return; }
        var patient = SelectedPatient();
        if (patient is null) { MessageBox.Show("Выберите пациента в таблице."); return; }
        if (patient.PendingRequestId is not int requestId)
        {
            MessageBox.Show("У выбранного пациента нет заявки на привязку.");
            return;
        }
        if (patient.PendingIsExpired)
        {
            MessageBox.Show("Код просрочен. Создайте новый QR-код.");
            return;
        }
        var vkId = patient.PendingVkUserId?.ToString() ?? "—";
        var answer = MessageBox.Show(
            $"Вы проверили личность пациента ВНЕ ВКонтакте?\n\n" +
            $"Пациент: {patient.FullName}\nVK ID: {vkId}\n\nПодтвердить привязку?",
            "Подтверждение личности", MessageBoxButtons.YesNo, MessageBoxIcon.Warning);
        if (answer != DialogResult.Yes) return;
        await _api.Confirm(requestId);
        MessageBox.Show("Аккаунт привязан к пациенту.");
        await LoadPatientsAsync(patient.Id);
    }

    private async Task LoadSurveysAsync()
    {
        if (_api is null) return;
        var patient = SelectedPatient();
        if (patient is null)
        {
            _surveysGrid.DataSource = null;
            _surveyStatus.Text = "Выберите пациента";
            _medicalDetails.Text = "Выберите пациента и опрос в таблице для просмотра всех ответов.";
            return;
        }
        var rows = await _api.GetMedicalSurveys(patient.Id);
        if (!_allDates.Checked)
        {
            var from = _dateFrom.Value.ToString("yyyy-MM-dd");
            var to = _dateTo.Value.ToString("yyyy-MM-dd");
            rows = rows.Where(r => string.CompareOrdinal(r.SurveyDate, from) >= 0 &&
                                   string.CompareOrdinal(r.SurveyDate, to) <= 0).ToList();
        }
        _surveysGrid.DataSource = null;
        _surveysGrid.DataSource = rows;
        var period = _allDates.Checked
            ? "за всё время"
            : _dateFrom.Value.Date == _dateTo.Value.Date
                ? $"за {_dateFrom.Value:dd.MM.yyyy}"
                : $"за {_dateFrom.Value:dd.MM.yyyy} – {_dateTo.Value:dd.MM.yyyy}";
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

    private async void DateFromChanged(object? sender, EventArgs e)
    {
        if (_adjustingDates) return;
        _adjustingDates = true;
        try
        {
            if (_dateFrom.Value.Date > _dateTo.Value.Date)
                _dateTo.Value = _dateFrom.Value.Date;
        }
        finally
        {
            _adjustingDates = false;
        }
        await Safe(LoadSurveysAsync);
    }

    private async void DateToChanged(object? sender, EventArgs e)
    {
        if (_adjustingDates) return;
        _adjustingDates = true;
        try
        {
            if (_dateTo.Value.Date < _dateFrom.Value.Date)
                _dateFrom.Value = _dateTo.Value.Date;
        }
        finally
        {
            _adjustingDates = false;
        }
        await Safe(LoadSurveysAsync);
    }

    private async void AllDatesChanged(object? sender, EventArgs e)
    {
        var rangeEnabled = !_allDates.Checked;
        _dateFrom.Enabled = rangeEnabled;
        _dateTo.Enabled = rangeEnabled;
        await Safe(LoadSurveysAsync);
    }

    private async Task RefreshPatientsFromTimerAsync()
    {
        if (_api is null)
        {
            await ConnectFromConfigAsync();
            return;
        }
        try
        {
            // Фоновая попытка не должна показывать модальное окно каждые 30 секунд.
            await LoadPatientsAsync(reloadResults: false);
            SetConnectionStatus("Подключено к локальному серверу", Color.DarkGreen);
        }
        catch
        {
            // Оставляем последние успешно загруженные данные до следующей попытки.
            SetConnectionStatus("Нет связи с сервером. Повторная попытка...", Color.DarkRed);
        }
    }

    private void NeedConnection() => MessageBox.Show("Нет подключения к серверу. Проверьте appsettings.json и запустите API.");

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
        _patientRefreshTimer.Stop();
        _patientRefreshTimer.Dispose();
        _api?.Dispose();
        _toolTip.Dispose();
        base.OnFormClosed(e);
    }
}
