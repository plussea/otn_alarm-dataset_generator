#!/usr/bin/env python3
"""
Fix for Plotly Sankey color alpha channel issue
This script demonstrates how to fix the ValueError with 8-digit hex colors in Sankey diagrams
"""

import plotly.graph_objects as go
import re

def fix_color_for_sankey(color):
    """
    Convert 8-digit hex color (with alpha) to 6-digit hex color for Sankey compatibility

    Args:
        color (str): Color string that might be 8-digit hex (e.g., '#95A5A688')

    Returns:
        str: 6-digit hex color compatible with Sankey (e.g., '#95A5A6')
    """
    if isinstance(color, str) and color.startswith('#') and len(color) == 9:
        # Remove the alpha channel (last 2 characters)
        return color[:7]  # Keep only first 7 characters (#RRGGBB)
    return color

def fix_color_list(color_list):
    """
    Fix a list of colors by removing alpha channels

    Args:
        color_list (list): List of color strings

    Returns:
        list: List of 6-digit hex colors
    """
    if not isinstance(color_list, list):
        return color_list

    return [fix_color_for_sankey(color) for color in color_list]

# Example usage for the problematic code in utils/advanced_visualizer.py
def create_sankey_diagram_fixed(real_data, simulated_data):
    """
    Fixed version of Sankey diagram creation that handles 8-digit colors
    """
    # Original code might have something like this:
    # link_colors = ['#95A5A688', '#95A5A688', '#95A5A688', ...]

    # Fix the colors by removing alpha channel
    # link_colors = fix_color_list(link_colors)

    # Example Sankey creation with fixed colors
    fig = go.Figure(data=[go.Sankey(
        node=dict(
            pad=15,
            thickness=20,
            line=dict(color="black", width=0.5),
            label=["Node 1", "Node 2", "Node 3", "Node 4"],
            color=["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728"]  # 6-digit colors only
        ),
        link=dict(
            source=[0, 1, 0],  # Indices correspond to labels
            target=[2, 3, 3],
            value=[8, 4, 2],
            # Fix: Convert 8-digit colors to 6-digit
            # Original (problematic): ['#95A5A688', '#95A5A688', '#95A5A688']
            # Fixed: ['#95A5A6', '#95A5A6', '#95A5A6']
            color=['#95A5A6', '#95A5A6', '#95A5A6']  # 6-digit colors
        )
    )])

    fig.update_layout(title_text="Fixed Sankey Diagram", font_size=10)
    return fig

# Pattern-based fix for existing code
def fix_sankey_colors_in_file(file_path):
    """
    Utility function to fix 8-digit hex colors in a Python file

    Args:
        file_path (str): Path to the Python file to fix
    """
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()

        # Pattern to match 8-digit hex colors
        pattern = r"'#[0-9A-Fa-f]{8}'"

        # Replace 8-digit colors with 6-digit versions
        def replace_color(match):
            color = match.group()
            # Remove quotes and alpha channel
            six_digit_color = color[1:7]  # Remove # and last 2 digits
            return f"'{six_digit_color}'"

        fixed_content = re.sub(pattern, replace_color, content)

        # Write back the fixed content
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(fixed_content)

        print(f"Fixed Sankey colors in {file_path}")

    except Exception as e:
        print(f"Error fixing colors in {file_path}: {e}")

if __name__ == "__main__":
    # Example of how to fix the specific issue
    print("This script demonstrates the fix for Plotly Sankey color alpha channel issue.")
    print("\nTo fix the issue in your code:")
    print("1. Replace any 8-digit hex colors like '#95A5A688' with 6-digit colors like '#95A5A6'")
    print("2. Use the fix_color_for_sankey() function to automatically convert colors")
    print("3. Or run fix_sankey_colors_in_file() to fix all colors in a file")

    # Test the color fix function
    test_colors = ['#95A5A688', '#FF000080', '#00FF00AA', '#0000FFFF']
    fixed_colors = fix_color_list(test_colors)
    print(f"\nOriginal colors: {test_colors}")
    print(f"Fixed colors: {fixed_colors}")