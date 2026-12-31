# SIMS Entity Set

The entities that get SIMS identities, with their child entities. Taken from the [standard target model](../../../../resources/target_models/sead_standard_model.yml), version 2.11.5, on 2026-12-18; the parentless bridge list below was updated for version 2.13.0 on 2026-12-25. It is not updated automatically; regenerate it when an entity's `role`, `identity_tracking` or `aggregate_parent` changes.

The [backfill proposal](BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md#entity-set-and-names) defines the set: every `tracked` or `reconciled` entity that has a table, 71 entities. A child entity, indented under its parent, gets no SIMS identity.

```text
tracked (5)
    dataset
        analysis_entity
            abundance
                abundance_modification
                abundance_property
            analysis_entity_age
            analysis_entity_dimension
            analysis_entity_prep_method
            analysis_value
                analysis_boolean_value
                analysis_categorical_value
                analysis_dating_range
                analysis_identifier
                analysis_integer_range
                analysis_integer_value
                analysis_note
                analysis_numerical_range
                analysis_numerical_value
                analysis_taxon_count
                analysis_value_dimension
            dendro_date
            geochronology
                geochron_reference
            measured_value
                measured_value_dimension
            relative_dating
        dataset_method
        dataset_submission
    sample
        sample_alt_ref
        sample_colour
        sample_coordinate
        sample_description
        sample_dimension
        sample_horizon
        sample_location
        sample_note
    sample_group
        lithology
        sample_group_coordinate
        sample_group_description
        sample_group_dimension
        sample_group_note
        sample_group_reference
    submission
    submission_task

reconciled (67)
    abundance_element
    abundance_element_group  (no table)
    activity_type
    age_type
    alt_ref_type
    chronology
    citation
    colour
    contact
    contact_type
    coordinate_method_dimension
    data_provider
    data_type
    data_type_group
    dataset_submission_type
    dating_lab
    dating_material
    dating_uncertainty
    dendro_lookup
    dimension
    ecocode_definition
        ecocode
    ecocode_group
    ecocode_system
    feature
        feature_property
    feature_type
    horizon
    identification_level
    language
    location
    location_type
    master_dataset
    method
    method_group
    modification_type
    project
    project_stage
    project_type
    property_type
    property_type_group
    rdb_system
        rdb_code
            rdb
    record_type
    relative_age_type
    relative_ages
        relative_age_reference
    sample_description_type
    sample_group_description_type
    sample_group_sampling_context
    sample_location_type
    sample_type
    season
    season_type
    site
        site_natgridref
        site_other_record
        site_preservation_status
        site_property
    site_type
    site_type_group
    species_association_type
    submission_state
    submission_task_type
    taxa
        species_association
        taxa_common_names
        taxa_measured_attributes
        taxa_reference_specimen
        taxa_seasonality
        taxa_synonyms
        taxonomic_order
        taxonomy_note
    taxa_tree_author
    taxa_tree_family
    taxa_tree_genus
    taxa_tree_order
    taxonomic_order_system
    unit
    value_class
    value_qualifier
    value_qualifier_symbol
    value_type
        value_type_item
```

## Bridge Entities Without A Parent

These 10 bridge entities are `derived`. They get no SIMS identity and are not part of the set. The entities each one links are in brackets. The other bridge entities have a parent and appear above as children.

```text
derived (10)
    abundance_ident_level  (abundance, identification_level)
    dataset_contact  (dataset, contact, contact_type)
    sample_desc_type_context  (sample_description_type, sample_group_sampling_context)
    sample_feature  (sample, feature)
    sample_group_desc_type_context  (sample_group_description_type, sample_group_sampling_context)
    sample_location_type_context  (sample_location_type, sample_group_sampling_context)
    site_location  (site, location)
    site_reference  (site, citation)
    site_site_type  (site, site_type)
    taxonomic_order_biblio  (citation, taxonomic_order_system)
```
