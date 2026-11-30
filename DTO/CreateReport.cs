using System.ComponentModel.DataAnnotations;
using System.Text.Json.Serialization;
using JaliscoProblemsAPI.Infrastructure;

namespace JaliscoProblemsAPI.DTOs.Reports;

public sealed class CreateReportRequestDTO : IValidatableObject
{
    [JsonPropertyName("title")]
    [Required(ErrorMessage = "Escribe un título para el reporte.")]
    [MaxLength(80, ErrorMessage = "El título debe tener hasta 80 caracteres.")]
    [RegularExpression(@"\A[^\r\n]*\z", ErrorMessage = "El título debe ocupar una sola línea.")]
    public string Title { get; set; } = string.Empty;

    [JsonPropertyName("description")]
    [MaxLength(255, ErrorMessage = "La descripción introducida es muy larga.")]
    public string? Description { get; set; } = string.Empty;

    [JsonPropertyName("type")]
    [Required(ErrorMessage = "Se necesita introducir un tipo de reporte.")]
    [MaxLength(20, ErrorMessage = "El tipo de reporte introducido es muy largo.")]
    [ValidReportCategory]
    public string Type { get; set; } = string.Empty;

    [JsonPropertyName("latitude")]
    [Range(-90d, 90d, ErrorMessage = "La latitud no es válida.")]
    public double Latitude { get; set; }

    [JsonPropertyName("longitude")]
    [Range(-180d, 180d, ErrorMessage = "La longitud no es válida.")]
    public double Longitude { get; set; }

    public IEnumerable<ValidationResult> Validate(ValidationContext validationContext)
    {
        if (!JaliscoCoverage.Contains(Latitude, Longitude))
            yield return new ValidationResult(JaliscoCoverage.OutsideMessage, [nameof(Latitude), nameof(Longitude)]);
    }
}
