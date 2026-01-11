#!/usr/bin/env python3
"""
Universal Audio to MP3 Optimizer - Convert and compress any audio format to optimized MP3
Supports batch processing with smart compression while preserving quality
Always outputs MP3 files regardless of input format
"""

import os
import sys
import subprocess
import argparse
import time
import threading
from pathlib import Path
from typing import List, Tuple, Optional
import json

class AudioOptimizer:
    def __init__(self):
        self.supported_formats = {'.mp3', '.m4a', '.aac', '.wav', '.flac', '.ogg', '.wma', '.opus'}
        
    def check_ffmpeg(self) -> bool:
        """Check if FFmpeg is installed and available"""
        try:
            subprocess.run(['ffmpeg', '-version'], 
                         capture_output=True, check=True)
            return True
        except (subprocess.CalledProcessError, FileNotFoundError):
            return False
    
    def get_audio_info(self, file_path: str) -> dict:
        """Get detailed audio file information"""
        try:
            cmd = [
                'ffprobe', '-v', 'quiet', '-print_format', 'json',
                '-show_format', '-show_streams', file_path
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)
            info = json.loads(result.stdout)
            
            audio_stream = next(
                (stream for stream in info['streams'] 
                 if stream['codec_type'] == 'audio'), None
            )
            
            return {
                'duration': float(info['format'].get('duration', 0)),
                'bitrate': int(info['format'].get('bit_rate', 0)),
                'size': int(info['format'].get('size', 0)),
                'sample_rate': int(audio_stream.get('sample_rate', 44100)) if audio_stream else 44100,
                'channels': int(audio_stream.get('channels', 2)) if audio_stream else 2,
                'codec': audio_stream.get('codec_name', 'unknown') if audio_stream else 'unknown'
            }
        except Exception as e:
            print(f"Error getting info for {file_path}: {e}")
            return {}
    
    def calculate_optimal_settings(self, info: dict, target_quality: str = 'high') -> dict:
        """Calculate optimal encoding settings based on source file"""
        settings = {}
        
        # Quality presets
        quality_presets = {
            'ultra': {'mp3_quality': 0, 'm4a_bitrate': 320, 'sample_rate': None},
            'high': {'mp3_quality': 2, 'm4a_bitrate': 256, 'sample_rate': 44100},
            'medium': {'mp3_quality': 4, 'm4a_bitrate': 192, 'sample_rate': 44100},
            'light': {'mp3_quality': 6, 'm4a_bitrate': 128, 'sample_rate': 44100}
        }
        
        preset = quality_presets.get(target_quality, quality_presets['high'])
        
        # Smart bitrate adjustment based on source
        source_bitrate = info.get('bitrate', 320000) // 1000  # Convert to kbps
        
        # Don't upscale bitrate
        if preset['m4a_bitrate'] > source_bitrate:
            preset['m4a_bitrate'] = min(source_bitrate, 320)
        
        # Adjust sample rate if needed
        source_sample_rate = info.get('sample_rate', 44100)
        if preset['sample_rate'] and preset['sample_rate'] > source_sample_rate:
            preset['sample_rate'] = source_sample_rate
        
        return preset
    
    def optimize_mp3(self, input_path: str, output_path: str, settings: dict) -> bool:
        """Convert any audio format to optimized MP3 using LAME encoder"""
        try:
            cmd = [
                'ffmpeg', '-i', input_path, '-y',
                '-codec:a', 'libmp3lame',
                '-q:a', str(settings['mp3_quality']),  # VBR quality (0-9, lower = better)
                '-af', 'lowpass=19000',   # Audio filter: lowpass at 19kHz
                '-progress', 'pipe:1',    # Show progress to stdout
                '-nostats',               # Don't show detailed stats
            ]
            
            # Add sample rate if specified
            if settings.get('sample_rate'):
                cmd.extend(['-ar', str(settings['sample_rate'])])
            
            # Optimize for joint stereo (let LAME decide automatically)
            cmd.extend(['-joint_stereo', '1'])
            
            cmd.append(output_path)
            
            # Run with real-time output
            print(f"    Converting... ", end='', flush=True)
            process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, 
                                     universal_newlines=True, bufsize=1)
            
            # Show progress dots
            import threading
            import time
            
            def show_progress():
                while process.poll() is None:
                    print('.', end='', flush=True)
                    time.sleep(1)
            
            progress_thread = threading.Thread(target=show_progress)
            progress_thread.daemon = True
            progress_thread.start()
            
            stdout, stderr = process.communicate()
            progress_thread.join(timeout=0.1)
            print()  # New line after progress dots
            
            if process.returncode != 0:
                print(f"FFmpeg error: {stderr}")
                return False
            
            return True
            
        except Exception as e:
            print(f"Error converting to MP3: {e}")
            return False
    
    def optimize_m4a(self, input_path: str, output_path: str, settings: dict) -> bool:
        """Optimize M4A file using AAC encoder"""
        try:
            cmd = [
                'ffmpeg', '-i', input_path, '-y',
                '-codec:a', 'aac',
                '-b:a', f"{settings['m4a_bitrate']}k",
                '-profile:a', 'aac_he_v2',  # High efficiency AAC
                '-movflags', '+faststart',   # Optimize for streaming
            ]
            
            # Add sample rate if specified
            if settings.get('sample_rate'):
                cmd.extend(['-ar', str(settings['sample_rate'])])
            
            cmd.append(output_path)
            
            result = subprocess.run(cmd, capture_output=True, text=True, check=True)
            return True
        except subprocess.CalledProcessError as e:
            print(f"Error optimizing M4A: {e.stderr}")
            return False
    
    def optimize_file(self, input_path: str, output_dir: str, 
                     target_quality: str = 'high', keep_original: bool = True) -> Tuple[bool, dict]:
        """Optimize a single audio file and output as MP3"""
        
        input_path = Path(input_path)
        if not input_path.exists():
            return False, {'error': 'File not found'}
        
        if input_path.suffix.lower() not in self.supported_formats:
            return False, {'error': f'Unsupported format: {input_path.suffix}'}
        
        # Get file info
        info = self.get_audio_info(str(input_path))
        if not info:
            return False, {'error': 'Could not read file info'}
        
        # Calculate optimal settings
        settings = self.calculate_optimal_settings(info, target_quality)
        
        # Prepare output path - ALWAYS output as MP3
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        
        output_name = f"{input_path.stem}_optimized.mp3"
        output_path = output_dir / output_name
        
        # Always optimize to MP3 format regardless of input
        success = self.optimize_mp3(str(input_path), str(output_path), settings)
        
        if success:
            # Get optimized file info
            optimized_info = self.get_audio_info(str(output_path))
            
            # Calculate compression ratio
            original_size = info.get('size', 0)
            optimized_size = optimized_info.get('size', 0)
            compression_ratio = (1 - optimized_size / original_size) * 100 if original_size > 0 else 0
            
            result = {
                'success': True,
                'input_file': str(input_path),
                'output_file': str(output_path),
                'original_size': original_size,
                'optimized_size': optimized_size,
                'compression_ratio': f"{compression_ratio:.1f}%",
                'size_reduction': f"{(original_size - optimized_size) / 1024 / 1024:.2f} MB"
            }
            
            return True, result
        else:
            return False, {'error': 'Optimization failed'}
    
    def batch_optimize(self, input_dir: str, output_dir: str, 
                      target_quality: str = 'high', recursive: bool = False) -> List[dict]:
        """Optimize all audio files in a directory"""
        
        input_path = Path(input_dir)
        if not input_path.exists():
            return [{'error': 'Input directory not found'}]
        
        # Find all audio files
        pattern = "**/*" if recursive else "*"
        audio_files = []
        
        for ext in self.supported_formats:
            audio_files.extend(input_path.glob(f"{pattern}{ext}"))
            audio_files.extend(input_path.glob(f"{pattern}{ext.upper()}"))
        
        if not audio_files:
            return [{'error': 'No audio files found'}]
        
        results = []
        total_files = len(audio_files)
        
        print(f"Found {total_files} audio files to optimize...")
        
        for i, file_path in enumerate(audio_files, 1):
            print(f"\nProcessing {i}/{total_files}: {file_path.name}")
            print(f"  Size: {file_path.stat().st_size / 1024 / 1024:.2f} MB")
            
            start_time = time.time()
            success, result = self.optimize_file(
                str(file_path), output_dir, target_quality
            )
            end_time = time.time()
            
            result['file_number'] = f"{i}/{total_files}"
            result['processing_time'] = f"{end_time - start_time:.1f}s"
            results.append(result)
            
            if success:
                print(f"  ✓ Completed in {result['processing_time']}")
                print(f"  ✓ Reduced by {result['compression_ratio']} ({result['size_reduction']})")
            else:
                print(f"  ✗ Failed: {result.get('error', 'Unknown error')}")
        
        return results

def main():
    parser = argparse.ArgumentParser(
        description='Universal Audio to MP3 Optimizer - Convert any audio format to optimized MP3'
    )
    
    parser.add_argument('input', help='Input file or directory')
    parser.add_argument('-o', '--output', default='./optimized', 
                       help='Output directory (default: ./optimized)')
    parser.add_argument('-q', '--quality', 
                       choices=['ultra', 'high', 'medium', 'light'],
                       default='high', help='Target quality level')
    parser.add_argument('-r', '--recursive', action='store_true',
                       help='Process directories recursively')
    parser.add_argument('--no-check', action='store_true',
                       help='Skip FFmpeg availability check')
    
    args = parser.parse_args()
    
    optimizer = AudioOptimizer()
    
    # Check FFmpeg availability
    if not args.no_check and not optimizer.check_ffmpeg():
        print("Error: FFmpeg not found. Please install FFmpeg:")
        print("  Windows: Download from https://ffmpeg.org/download.html")
        print("  macOS: brew install ffmpeg")
        print("  Ubuntu/Debian: sudo apt install ffmpeg")
        print("  Or use --no-check to skip this verification")
        sys.exit(1)
    
    input_path = Path(args.input)
    
    if input_path.is_file():
        # Single file optimization
        print(f"Optimizing single file: {input_path}")
        success, result = optimizer.optimize_file(
            str(input_path), args.output, args.quality
        )
        
        if success:
            print(f"✓ Success! Reduced by {result['compression_ratio']}")
            print(f"  Output: {result['output_file']}")
        else:
            print(f"✗ Failed: {result.get('error', 'Unknown error')}")
    
    elif input_path.is_dir():
        # Batch optimization
        print(f"Optimizing directory: {input_path}")
        results = optimizer.batch_optimize(
            str(input_path), args.output, args.quality, args.recursive
        )
        
        # Summary
        successful = [r for r in results if r.get('success')]
        failed = [r for r in results if not r.get('success')]
        
        if successful:
            total_original = sum(r.get('original_size', 0) for r in successful)
            total_optimized = sum(r.get('optimized_size', 0) for r in successful)
            total_saved = (total_original - total_optimized) / 1024 / 1024
            total_compression = (1 - total_optimized / total_original) * 100 if total_original > 0 else 0
            
            print(f"\n📊 Summary:")
            print(f"  Successfully optimized: {len(successful)} files")
            print(f"  Total space saved: {total_saved:.2f} MB")
            print(f"  Average compression: {total_compression:.1f}%")
        
        if failed:
            print(f"  Failed: {len(failed)} files")
    
    else:
        print(f"Error: {input_path} is not a valid file or directory")
        sys.exit(1)

if __name__ == '__main__':
    main()