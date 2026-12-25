"""Parser tests on titles written in the usual Indian store formats (none from the test split)."""

import pytest

from pme.attrs import mismatches, parse


@pytest.mark.parametrize(
    "title, ram, storage",
    [
        ("Samsung Galaxy M35 5G (Daybreak Blue, 6GB RAM, 128GB Storage)", {6}, {128}),
        ("REDMI Note 14 5G (Titan Black, 128 GB) (6 GB RAM)", {6}, {128}),
        ("OnePlus Nord CE4 | 8GB+256GB | Celadon Marble | Snapdragon 7 Gen 3", {8}, {256}),
        ("SAMSUNG Galaxy S24 FE 5G (8GB RAM, 512GB, Mint)", {8}, {512}),
        ("Apple MacBook Air M4 - (16 GB/512 GB SSD/macOS Sequoia) MW133HN/A", {16}, {512}),
        ("Lenovo IdeaPad Slim 3 Core i5 (16GB RAM/1TB SSD/15.6 inch)", {16}, {1024}),
        ("SanDisk Ultra Dual Drive 64 GB USB 3.0 Pen Drive", set(), {64}),
        ("Mi 20000 mAh 33 W Power Bank (Black, Lithium Polymer)", set(), set()),
    ],
)
def test_memory(title, ram, storage):
    a = parse(title)
    assert (a.ram_gb, a.storage_gb) == (ram, storage)


@pytest.mark.parametrize(
    "title, quantity",
    [
        ("Tata Salt Vacuum Evaporated Iodised Salt, 1 kg", (1000, "g", 1)),
        ("Fortune Sunlite Refined Sunflower Oil, 1 L Pouch", (1000, "ml", 1)),
        ("Head & Shoulders Anti Dandruff Shampoo 340ml", (340, "ml", 1)),
        ("Surf Excel Easy Wash Detergent Powder 1.5 kg", (1500, "g", 1)),
        ("Cadbury Dairy Milk Chocolate Bar, 4 x 13.2 g", (13.2, "g", 4)),
        ("Maggi 2-Minute Masala Noodles (Pack of 12, 70 g each)", (70, "g", 12)),
        ("Kissan Fresh Tomato Ketchup, 900 Gm Pouch", (900, "g", 1)),
        ("Quaker Oats, 12g Protein per serving, Pouch (1 kg)", (1000, "g", 1)),
        ("Duracell Ultra AA Alkaline Batteries, Pack of 8", (1, "count", 8)),
        ("Classmate Long Notebook 6 pcs", (6, "count", 1)),
        ("Samsung Galaxy S25 5G (Navy, 256 GB)", None),  # 5G is the network
    ],
)
def test_quantity(title, quantity):
    assert parse(title).quantity == quantity


@pytest.mark.parametrize(
    "title, colours",
    [
        ("vivo T4 5G (Emerald Blaze, 256 GB) (8 GB RAM)", {"green"}),
        ("Google Pixel 10 (Obsidian, 256 GB) (12 GB RAM)", {"black"}),
        ("SAMSUNG Galaxy S25 5G (12GB RAM, 256GB, Navy)", {"blue"}),
        ("Samsung Galaxy S25 Ultra (Titanium Gray, 256 GB)", {"grey"}),
        ("OnePlus 15 | 12GB+256GB | Sand Storm", {"brown"}),
        ("Apple iPhone 16 (Ultramarine, 128 GB)", set()),  # unknown names say nothing
    ],
)
def test_colours(title, colours):
    assert parse(title).colours == colours


@pytest.mark.parametrize(
    "title, models",
    [
        ("Samsung Galaxy S25 Ultra 5G (Titanium Gray, 256 GB)", {"s25 ultra"}),
        ("Apple iPhone 16 Pro Max (Desert Titanium, 256 GB)", {"16 pro max"}),
        ("Sony WH-1000XM5 Wireless Noise Cancelling Headphones", {"wh-1000xm5"}),
        ("Sony WH-CH720N/BZIN Bluetooth Headphones (Black)", {"wh-ch720n"}),
        ("OnePlus 15 | 12GB+256GB | Snapdragon 8 Elite Gen 5 | 7300mAh", {"15", "8"}),
        ("Motorola Edge 70 Fusion 5G | 50MP + 13MP Camera | 6.78-inch", {"70 fusion"}),
        ("boAt Airdopes 141 with 42H Playtime", {"141"}),
        ("Xiaomi Power Bank 4i 20000mAh Sonic Charge", {"4i"}),
        ("Tata Salt Lite (15% Less Sodium) (1 kg)", set()),
        ("Saffola Masala Oats Ready in 3 mins, 2 x 500 g", set()),
        ("Apple AirPods Pro (2nd Generation)", set()),
    ],
)
def test_models(title, models):
    assert parse(title).models == models


@pytest.mark.parametrize(
    "title, condition",
    [
        ("Apple iPhone 13 (128GB) - Midnight (Renewed)", "refurbished"),
        ("Samsung Galaxy S23 5G Refurbished", "refurbished"),
        ("OnePlus 12 (Open Box)", "open_box"),
        ("Apple iPhone 15 Pre-Activated", "pre_activated"),
        ("Samsung Galaxy S22 (Pre-Owned)", "used"),
        ("Mamaearth Activated Charcoal Face Wash 100 ml", "new"),
    ],
)
def test_condition(title, condition):
    assert parse(title).condition == condition


def test_bundle_region_and_years():
    assert parse("Dettol Handwash Refill 750 ml + Dettol Handwash Pump 200 ml").bundle
    assert parse("Nivea Men Grooming Combo").bundle
    assert parse("OnePlus 12 with Charger").bundle
    assert not parse("Motorola Edge 70 | 50MP + 13MP Camera").bundle
    assert not parse("OnePlus 15 | 12GB+256GB").bundle
    assert parse("Apple iPhone 15 (International Version)").imported
    assert parse("Apple MacBook Air (2024)").years == {"2024"}
    assert parse("Apple AirPods Pro (2nd Generation)").years == {"gen 2"}


@pytest.mark.parametrize(
    "a, b, expected",
    [
        (
            "Samsung Galaxy S25 5G (Navy, 12GB RAM, 256GB Storage)",
            "SAMSUNG Galaxy S25 5G Snapdragon (Navy, 256 GB) (12 GB RAM)",
            [],
        ),
        (
            "vivo T4 5G (Emerald Blaze, 128 GB) (8 GB RAM)",
            "vivo T4 5G (Emerald Blaze, 256 GB) (8 GB RAM)",
            ["storage"],
        ),
        (
            "OnePlus Nord 6 | 8GB+256GB | Pitch Black",
            "OnePlus Nord 6 (Pitch Black, 256 GB) (12 GB RAM)",
            ["ram"],
        ),
        (
            "OnePlus Nord 6 | 8GB+256GB | Pitch Black",
            "OnePlus Nord 6 (Fresh Mint, 256 GB) (8 GB RAM)",
            ["colour"],
        ),
        (
            "boAt Airdopes 311 Pro Bluetooth Headset",
            "boAt Airdopes 311 Pro TWS Earbuds (Dusk Blue)",
            [],
        ),
        ("Amul Salted Butter (2 x 100 g)", "Amul Pasteurised Salted Butter (100 g)", ["pack_size"]),
        ("Fortune Sunlite Sunflower Oil 1 L", "Fortune Sunlite Sunflower Oil (1000 ml)", []),
        (
            "Fortune Sunlite Sunflower Oil (870 g)",
            "Fortune Sunlite Sunflower Oil 1 L",
            [],
        ),  # g vs ml
        (
            "Apple iPhone 13 (128GB) - Midnight (Renewed)",
            "Apple iPhone 13 (Midnight, 128 GB)",
            ["condition"],
        ),
        (
            "Samsung Galaxy S25 Plus 5G (Navy, 256 GB)",
            "Samsung Galaxy S25 5G (Navy, 256 GB)",
            ["different_model"],
        ),
        (
            "Google Pixel 10 (Obsidian, 256 GB)",
            "Google Pixel 11 (Indigo, 512 GB)",
            ["storage", "colour", "different_model"],
        ),
        ("Apple MacBook Air (2024)", "Apple MacBook Air (2025)", ["model_year"]),
        (
            "Dettol Original Handwash 750 ml + Dettol Pump 200 ml",
            "Dettol Original Handwash (750 ml)",
            ["bundle"],
        ),
        ("Apple iPhone 15 (International Version)", "Apple iPhone 15", ["region"]),
    ],
)
def test_mismatches(a, b, expected):
    assert mismatches(parse(a), parse(b)) == expected
    assert mismatches(parse(b), parse(a)) == expected  # symmetric
