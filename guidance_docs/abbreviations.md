# Abbreviations

The [technical constraints](technical-constraints.md) define requirements; this glossary adds none. Regression metrics apply if you investigate a predictive model.

| Abbreviation | Meaning | Use in this project |
| :--- | :--- | :--- |
| **AI** | Artificial Intelligence | Techniques for tasks such as prediction or language processing. The project requires investigation; a completed feature is optional. |
| **API** | Application Programming Interface | A way for software systems to exchange data or services; one option for accessing EPC data. |
| **BI** | Business Intelligence | Tools and techniques used to explore, analyse and present data. Microsoft Power BI Desktop is one option for initial exploration. |
| **CLI** | Command-Line Interface | A text-based user interface. Your team can choose this or another suitable interface for the product. |
| **CPIH** | Consumer Prices Index including owner occupiers' housing costs | The ONS inflation index used to express historic property prices in March 2026 money. |
| **CSV** | Comma-Separated Values | A plain-text tabular file format. HM Land Registry Price Paid Data is supplied in CSV form. |
| **EPC** | Energy Performance Certificate | Property energy information; an optional enrichment source within agreed scope. |
| **ERD** | Entity Relationship Diagram | A diagram of tables, keys and relationships; one form of database design [evidence](evidence-checklist.md). |
| **ETL** | Extract, Transform, Load | A common data-engineering pattern: obtain source data, clean/transform it, then load it into a target system such as PostgreSQL. |
| **HMLR** | HM Land Registry | The organisation providing the Price Paid Data used as the principal project dataset. |
| **MAE** | Mean Absolute Error | A regression metric showing the average absolute difference between predicted and actual property values. |
| **MAPE** | Mean Absolute Percentage Error | An optional regression metric that expresses prediction error as a percentage. It should be interpreted carefully when actual values are small. |
| **ML** | Machine Learning | Techniques that learn patterns from data; a possible focus for your AI investigation. A completed model is optional. |
| **MVP** | Minimum Viable Product | The smallest product that meets the agreed core customer need and can be demonstrated reliably. |
| **ONS** | Office for National Statistics | The organisation providing CPIH and postcode/geography data used by the project. |
| **PPD** | Price Paid Data | HM Land Registry transaction data containing the price and details of property sales in England and Wales. |
| **PR** | Pull Request | A GitHub mechanism for proposing, reviewing and merging changes from a branch into the shared codebase. |
| **R²** | Coefficient of Determination | A regression metric indicating how much of the variation in the target value is explained by the model. |
| **RMSE** | Root Mean Squared Error | A regression error metric that gives greater weight to larger prediction errors. |
| **SQL** | Structured Query Language | The language used to create, query and manipulate the PostgreSQL database. |
| **UPRN** | Unique Property Reference Number | A unique identifier for an addressable location. It can help with EPC matching, but is not supplied directly in Price Paid Data. |
