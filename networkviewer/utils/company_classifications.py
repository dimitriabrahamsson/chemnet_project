"""Read classification categories and reported chemical relationships."""

ROLE_LABELS = {
    "manufacturer": "Manufacturer",
    "importer": "Importer",
    "downstream_processor": "Reported downstream processing",
    "downstream_user": "Reported downstream use",
    "downstream_consumer": "Reported consumer or commercial use",
    "downstream_use_unspecified": "Downstream use unspecified",
    "downstream_consumer_unspecified": "Consumer or commercial use unspecified",
    "manufacturer_importer_unspecified": "Manufacture/import activity unspecified",
    "manufacturer_importer_activity_withheld": "Manufacture/import activity withheld",
    "tri_reporter": "TRI reporter",
    "distributor": "Distributor",
    "testing_lab": "Testing laboratory",
    "research_and_development": "Research and development",
    "chemical_waste_management": "Chemical waste management",
    "other_chemical_activity": "Other chemical activity",
}

ROLE_DEFINITIONS = {
    "manufacturer": "The source reports or indicates chemical manufacturing.",
    "importer": "The source reports or indicates chemical importation.",
    "downstream_processor": "A reported downstream operation processes the chemical; the reporting company is not necessarily the processor.",
    "downstream_user": "A reported downstream operation uses the chemical; the reporting company is not necessarily the user.",
    "downstream_consumer": "The chemical is reported in a consumer or commercial product category; this does not establish that the reporting company uses it.",
    "downstream_use_unspecified": "The downstream processing or use operation was reported as not known.",
    "downstream_consumer_unspecified": "The consumer or commercial product category was reported as not known.",
    "manufacturer_importer_unspecified": "The source did not specify the CDR manufacture/import activity.",
    "manufacturer_importer_activity_withheld": "The CDR manufacture/import activity was marked confidential business information (CBI).",
    "tri_reporter": "A facility reported the chemical to the EPA Toxics Release Inventory (TRI); this alone does not establish a specific role.",
    "distributor": "The source indicates chemical distribution or wholesale activity.",
    "testing_lab": "The source indicates laboratory testing activity.",
    "research_and_development": "The source indicates research or development activity.",
    "chemical_waste_management": "The source indicates chemical or hazardous waste management activity.",
    "other_chemical_activity": "The source describes another chemical-related activity not assigned a more specific role.",
}


def get_relationship_key():
    return [
        {"relation_type": role, "label": label, "description": ROLE_DEFINITIONS[role]}
        for role, label in ROLE_LABELS.items()
    ]


def get_company_classification_details(company, classifications):
    name = company.strip() if isinstance(company, str) else ""
    value = classifications.get(name)
    if value is None and name:
        matches = [entry for key, entry in classifications.items() if key.strip().casefold() == name.casefold()]
        if len(matches) == 1:
            value = matches[0]
    if isinstance(value, str):
        return {"category": value, "chemical_relationships": []}
    if not isinstance(value, dict):
        return {"category": "Unknown", "chemical_relationships": []}
    category = value.get("category")
    relationships = value.get("chemical_relationships")
    formatted = []
    if isinstance(relationships, list):
        for relationship in relationships:
            if not isinstance(relationship, dict):
                continue
            role = relationship.get("relation_type")
            if not isinstance(role, str) or not role.strip():
                continue
            formatted.append({
                **relationship,
                "label": ROLE_LABELS.get(role, role.replace("_", " ").capitalize()),
            })
    return {
        "category": category if isinstance(category, str) else "Unknown",
        "chemical_relationships": formatted,
    }