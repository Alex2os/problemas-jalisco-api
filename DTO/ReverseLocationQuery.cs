using System.ComponentModel.DataAnnotations;
using JaliscoProblemsAPI.Infrastructure;

namespace JaliscoProblemsAPI.DTOs.Locations;

public sealed class ReverseLocationQuery : IValidatableObject
{
    [Required, Range(-90d, 90d, ErrorMessage = "La latitud no es válida.")]
    public double? Latitude { get; set; }

    [Required, Range(-180d, 180d, ErrorMessage = "La longitud no es válida.")]
    public double? Longitude { get; set; }

    public IEnumerable<ValidationResult> Validate(ValidationContext validationContext)
    {
        if (Latitude is double latitude && Longitude is double longitude && !JaliscoCoverage.Contains(latitude, longitude))
            yield return new ValidationResult(JaliscoCoverage.OutsideMessage, [nameof(Latitude), nameof(Longitude)]);
    }
}
