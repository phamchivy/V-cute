# Hùng Phát JSC Product Crawler

Crawler system for extracting product data from Hùng Phát JSC website.

## Installation

1. Install required packages (Virtual Environment):
```bash
pip install -r requirements.txt
```

## Usage

### Basic Crawling
```bash
python -m pipelines.crawl.run_crawler --mode crawl
```

### Site Structure Discovery
```bash
python -m pipelines.crawl.run_crawler --mode discover
```

### Data Processing
```bash
python -m pipelines.crawl.run_crawler --mode process
```

### Image Download
```bash
python -m pipelines.crawl.run_crawler --mode download
```

### Advanced Options
```bash
# Limit crawling to 100 products
python -m pipelines.crawl.run_crawler --mode crawl --limit 100

# Crawl with custom delay
python -m pipelines.crawl.run_crawler --mode crawl --delay 3

# Verbose logging
python -m pipelines.crawl.run_crawler --mode crawl --verbose
```

## Output Structure

```
data/
├── raw_data/                   # Raw JSON data
├── processed_data/             # Processed CSV/JSON
├── images/                     # Product images
└── metadata/                   # Crawl logs & reports
```

## Features

- Respectful crawling with configurable delays
- Comprehensive data extraction
- Image downloading with size limits
- Data analysis and visualization
- Duplicate detection and handling
- Vietnamese text processing
- Error handling and logging

## Data Fields

Each product includes:
- Basic info (name, category, ID)
- Specifications (material, size, dimensions)
- Features and capabilities
- Images (main, gallery, detail)
- Metadata (crawl date, source URL)

## Customization

Edit `config/` to modify:
- Crawling delays and timeouts
- User agent rotation
- Directory structure
- Category classifications