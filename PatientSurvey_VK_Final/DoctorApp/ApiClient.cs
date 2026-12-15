using System.Net;
using System.Text;
using System.Text.Json;

namespace DoctorApp;

internal sealed class ApiClient : IDisposable
{
    private readonly HttpClient _http;
    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNameCaseInsensitive = true
    };

    public ApiClient(string baseUrl, string apiKey)
    {
        if (!Uri.TryCreate(baseUrl.TrimEnd('/') + "/", UriKind.Absolute, out var address)
            || address.Scheme != "http" || !address.IsLoopback)
            throw new InvalidOperationException("Для тестовой версии разрешён только http://127.0.0.1:8000");
        if (string.IsNullOrWhiteSpace(apiKey))
            throw new InvalidOperationException("Введите ключ администратора из .env");

        _http = new HttpClient { BaseAddress = address, Timeout = TimeSpan.FromSeconds(15) };
        _http.DefaultRequestHeaders.Add("X-Admin-Key", apiKey.Trim());
    }

    public Task<List<PatientRecord>> GetPatients() => Get<List<PatientRecord>>("patients");
    public Task<List<RegistrationRecord>> GetPending() => Get<List<RegistrationRecord>>("registrations/pending");
    public Task<List<MedicalSurveyRecord>> GetMedicalSurveys(int patientId) => Get<List<MedicalSurveyRecord>>($"patients/{patientId}/medical-surveys");
    public Task<CreatedPatient> CreatePatient(string fullName) => Post<CreatedPatient>("patients", new { full_name = fullName });
    public Task<InviteRecord> CreateInvite(int patientId) => Post<InviteRecord>($"patients/{patientId}/invite", null);
    public Task Confirm(int requestId) => Post<object>($"registrations/{requestId}/confirm", null);

    private async Task<T> Get<T>(string path)
    {
        using var response = await _http.GetAsync(path);
        return await Read<T>(response);
    }

    private async Task<T> Post<T>(string path, object? body)
    {
        using var content = body == null ? null : new StringContent(
            JsonSerializer.Serialize(body), Encoding.UTF8, "application/json");
        using var response = await _http.PostAsync(path, content);
        return await Read<T>(response);
    }

    private static async Task<T> Read<T>(HttpResponseMessage response)
    {
        var payload = await response.Content.ReadAsStringAsync();
        if (!response.IsSuccessStatusCode)
        {
            string message = payload;
            try
            {
                using var doc = JsonDocument.Parse(payload);
                if (doc.RootElement.TryGetProperty("detail", out var detail))
                    message = detail.ToString();
            }
            catch (JsonException) { }
            throw new InvalidOperationException($"HTTP {(int)response.StatusCode}: {message}");
        }
        var result = JsonSerializer.Deserialize<T>(payload, JsonOptions);
        return result ?? throw new InvalidOperationException("Сервер вернул пустой ответ");
    }

    public void Dispose() => _http.Dispose();
}
