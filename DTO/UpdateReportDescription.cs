using System.ComponentModel.DataAnnotations;
using System.Text.Json.Serialization;

namespace JaliscoProblemsAPI.DTOs.Reports;

public sealed class UpdateReportDescriptionRequestDTO
{
    [Required(AllowEmptyStrings = true), MaxLength(255)]
    [JsonPropertyName("description")]
    public string Description { get; set; } = null!;

    [Required(AllowEmptyStrings = true), MaxLength(255)]
    [JsonPropertyName("expected_description")]
    public string ExpectedDescription { get; set; } = null!;
}
