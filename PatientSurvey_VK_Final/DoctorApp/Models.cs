using System.Text.Json;
using System.Text.Json.Serialization;

namespace DoctorApp;

internal sealed class PatientRecord
{
    [JsonPropertyName("id")] public int Id { get; set; }
    [JsonPropertyName("full_name")] public string FullName { get; set; } = "";
    [JsonPropertyName("vk_user_id")] public long? VkUserId { get; set; }
    [JsonPropertyName("linked_at")] public string? LinkedAt { get; set; }
    [JsonPropertyName("last_survey_at")] public string? LastSurveyAt { get; set; }
    [JsonPropertyName("today_status")] public string TodayStatus { get; set; } = "Нет ответа";
    [JsonPropertyName("reminders_enabled")] public bool RemindersEnabled { get; set; }
    [JsonPropertyName("urgent_today")] public bool UrgentToday { get; set; }
    public int? PendingRequestId { get; set; }
    public long? PendingVkUserId { get; set; }
    public bool PendingIsExpired { get; set; }
    public string VkIdDisplay => VkUserId?.ToString() ?? PendingVkUserId?.ToString() ?? "—";
    public string LinkDisplay => VkUserId is not null
        ? "Привязан"
        : PendingRequestId is not null
            ? (PendingIsExpired ? "Заявка просрочена" : "Ожидает подтверждения")
            : "Не привязан";
    public string RemindersDisplay => RemindersEnabled ? "Включены" : "Выключены";
    public string LastSurveyDisplay => DateHelper.Display(LastSurveyAt);
    public override string ToString() => FullName;
}

internal sealed class CreatedPatient
{
    [JsonPropertyName("id")] public int Id { get; set; }
}

internal sealed class RegistrationRecord
{
    [JsonPropertyName("request_id")] public int RequestId { get; set; }
    [JsonPropertyName("patient_id")] public int PatientId { get; set; }
    [JsonPropertyName("full_name")] public string FullName { get; set; } = "";
    [JsonPropertyName("requested_vk_user_id")] public long VkUserId { get; set; }
    [JsonPropertyName("expires_at")] public string ExpiresAt { get; set; } = "";
    [JsonPropertyName("is_expired")] public bool IsExpired { get; set; }
}

internal sealed class InviteRecord
{
    [JsonPropertyName("patient_id")] public int PatientId { get; set; }
    [JsonPropertyName("code")] public string Code { get; set; } = "";
    [JsonPropertyName("url")] public string Url { get; set; } = "";
    [JsonPropertyName("qr_png_base64")] public string QrPngBase64 { get; set; } = "";
    [JsonPropertyName("expires_in_minutes")] public int Minutes { get; set; }
}

internal static class DateHelper
{
    public static DateTime? Local(string? text) =>
        DateTimeOffset.TryParse(text, out var value) ? value.LocalDateTime : null;

    public static string Display(string? text) => Local(text)?.ToString("dd.MM.yyyy HH:mm") ?? "—";
}

// Ответы на ежедневный опросник (включая незавершённые).
internal sealed class MedicalAnswerRecord
{
    [JsonPropertyName("question")] public string Question { get; set; } = "";
    [JsonPropertyName("answer")] public string Answer { get; set; } = "";
}
internal sealed class MedicalAlertRecord
{
    [JsonPropertyName("description")] public string Description { get; set; } = "";
    [JsonPropertyName("created_at")] public string CreatedAt { get; set; } = "";
}
internal sealed class MedicalSurveyRecord
{
    [JsonPropertyName("survey_date")] public string SurveyDate { get; set; } = "";
    [JsonPropertyName("status")] public string Status { get; set; } = "";
    [JsonPropertyName("started_at")] public string StartedAt { get; set; } = "";
    [JsonPropertyName("completed_at")] public string? CompletedAt { get; set; }
    [JsonPropertyName("urgent")] public bool Urgent { get; set; }
    [JsonPropertyName("symptom_summary")] public string SymptomSummary { get; set; } = "—";
    [JsonPropertyName("symptoms")] public List<string> Symptoms { get; set; } = new();
    [JsonPropertyName("answer_items")] public List<MedicalAnswerRecord> AnswerItems { get; set; } = new();
    [JsonPropertyName("alerts")] public List<MedicalAlertRecord> Alerts { get; set; } = new();
    public string StatusDisplay => Status == "completed" ? "Пройден" : "В процессе";
    public string UrgentDisplay => Urgent ? "Да" : "—";
    public int AnswerCount => AnswerItems.Count;
    public string TimeDisplay => DateHelper.Display(CompletedAt ?? StartedAt);
}

internal sealed class AppConfig
{
    public string ApiBaseUrl { get; set; } = "";
    public string AdminApiKey { get; set; } = "";
    public static string ConfigPath => Path.Combine(AppContext.BaseDirectory, "appsettings.json");

    public static AppConfig Load()
    {
        if (!File.Exists(ConfigPath))
            throw new FileNotFoundException($"Файл настроек не найден: {ConfigPath}");

        var config = JsonSerializer.Deserialize<AppConfig>(
            File.ReadAllText(ConfigPath),
            new JsonSerializerOptions { PropertyNameCaseInsensitive = true });
        if (config is null)
            throw new InvalidOperationException("Файл настроек пуст.");
        if (string.IsNullOrWhiteSpace(config.ApiBaseUrl))
            throw new InvalidOperationException("В appsettings.json не указан ApiBaseUrl.");
        if (string.IsNullOrWhiteSpace(config.AdminApiKey))
            throw new InvalidOperationException("В appsettings.json не указан AdminApiKey.");
        return config;
    }
}
