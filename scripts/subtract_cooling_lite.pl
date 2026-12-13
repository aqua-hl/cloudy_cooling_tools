#! /usr/bin/perl

use Cwd qw(abs_path);
use File::Basename qw(basename dirname);
use File::Temp qw(tempdir);
use Scalar::Util qw(looks_like_number);
use POSIX qw(isfinite);

$debug = 0;

# autoflush STDOUT
$| = 1;

%metalComponentsOnly = ("cooling" => 1,
			"heating" => 1);

%{$omitComponents{cooling}} = ("CT C 0.0" => 1,
			       "hvFB 0.0" => 1);

$largeRunFile = shift @ARGV;
$smallRunFile = shift @ARGV;
$newRunFile = shift @ARGV;

unless (($largeRunFile) && ($smallRunFile) && ($newRunFile)) {
  die "Usage:
\t./subtract_cooling_lite.pl <run file 1> <run file 2> <new run file>
\tsuch that: (new run file) = (run file 1) - (run file 2).
"
}

$largePrefix = $largeRunFile;
$largePrefix =~ s/\.run$//;
$smallPrefix = $smallRunFile;
$smallPrefix =~ s/\.run$//;
$newPrefix = $newRunFile;
$newPrefix =~ s/\.run$//;
$newShortPrefix = basename($newPrefix);
$newBaseDir = dirname($newRunFile) . "/";
mkdir $newBaseDir or die "Could not create $newBaseDir: $!\n" unless -d $newBaseDir;

&getMapValues($largeRunFile,\@largeHeaderLines,\%largeRunStorage,\@largeLoopVars);
&getMapValues($smallRunFile,\@smallHeaderLines,\%smallRunStorage,\@smallLoopVars);

my %lookup;
foreach my $map (keys %smallRunStorage) {
    my $key = coordinateKey($smallRunStorage{$map}{loopVars}, \@smallLoopVars);
    die "Duplicate metal-free coordinates in $smallRunFile: $key\n" if exists $lookup{$key};
    $lookup{$key} = $map;
}

# Keep partial calculations out of the published result, including on a rerun.
my $stage = tempdir(".subtract-XXXXXX", DIR => $newBaseDir, CLEANUP => 1);
my $stagedPrefix = "$stage/$newShortPrefix";
&subtract(\%largeRunStorage,\@smallLoopVars,\%lookup);
&writeRunFile(\@largeHeaderLines, "$stage/manifest");

foreach my $path ($newRunFile, map { "${newPrefix}_run$_.dat" } keys %largeRunStorage) {
    die "Output path is not a regular file: $path\n" if -e $path && !-f $path;
}
if (-e $newRunFile) {
    my $dest = abs_path($newRunFile);
    die "Output manifest would replace an input manifest: $dest\n"
        if $dest eq abs_path($largeRunFile) || $dest eq abs_path($smallRunFile);
    rename($newRunFile, "$stage/previous.run") or die "Could not replace $newRunFile: $!\n";
}
foreach my $map (keys %largeRunStorage) {
    my $suffix = "_run$map.dat";
    rename("$stagedPrefix$suffix", "$newPrefix$suffix") or die "Could not publish $newPrefix$suffix: $!\n";
}
rename("$stage/manifest", $newRunFile) or die "Could not publish $newRunFile: $!\n";

sub coordinateKey {
    my ($values, $names) = @_;
    my @coordinates;
    foreach my $name (@$names) {
        die "Missing coordinate $name in enriched or metal-free manifest.\n" unless exists $$values{$name};
        my $value = $$values{$name};
        push @coordinates, finiteNumber($value) ? sprintf("%.17g", 0 + $value) : $value;
    }
    return join "\t", @coordinates;
}

sub writeRunFile {
  my ($headerPtr, $path) = @_;

  print "Writing run file: $newRunFile.\n";

  open (OUT, ">", $path) or die "Could not create $path: $!\n";
  foreach $line (@$headerPtr) {
    if ($line =~ /^\# Run started/) {
      print OUT "# Subtraction started " . scalar (localtime) . "\n" or die "Could not write $path: $!\n";
      print OUT $line ."\n" or die "Could not write $path: $!\n";
    }
	elsif ($line =~ /^\# outputFilePrefix/) {
	  print OUT "# outputFilePrefix = $newShortPrefix\n" or die "Could not write $path: $!\n";
	}
    elsif ($line =~ /^\# outputDir/) {
      print OUT "# outputDir = $newBaseDir\n" or die "Could not write $path: $!\n";
    }
    else {
      print OUT $line . "\n" or die "Could not write $path: $!\n";
    }
  }
  close (OUT) or die "Could not finish $path: $!\n";
}

sub subtract {
    my ($largeRunPtr,$smallLoopVarsPtr,$lookupPtr) = @_;

    my @largeMaps = sort {$a <=> $b} (keys %$largeRunPtr);

    my $startTime = time;
    my $timeElapsed, $timeLeft, $speed;
    my $totalMaps = scalar @largeMaps;
    my $output;

    foreach $largeMap (@largeMaps) {
        my $key = coordinateKey($$largeRunPtr{$largeMap}{loopVars}, $smallLoopVarsPtr);
        die "No metal-free match for enriched map $largeMap at coordinates $key.\n" unless exists $$lookupPtr{$key};
        my $match = $$lookupPtr{$key};
	$timeElapsed = time - $startTime;
	if ($timeElapsed > 0) {
	  $speed = $largeMap / $timeElapsed;
	  $timeLeft = ($totalMaps - $largeMap) / $speed;
	}
	else {
	  $timeLeft = -1;
	}
	print " " x length $output;
	print "\r";
	$output = sprintf "Subtracting maps: %d - %d. (Time remaining: %s, %.2f map/s)\r",
	  $largeMap,$match,timeConvert($timeLeft),$speed;
	print $output;
	&subtractMap($largeMap,$match);
    }
    print "\n";
}

sub timeConvert {
  my ($sec) = @_;

  if ($sec < 0) {
    return "--:--:--";
  }

  my $minutes = int($sec/60);
  my $seconds = $sec % 60;
  my $hours = int($minutes/60);
  $minutes = $minutes % 60;

  return sprintf "%02d:%02d:%02d",$hours,$minutes,$seconds;
}

sub subtractMap {
    my ($largeMap,$smallMap) = @_;

    my @largeTe,@largeHeating,@largeCooling,@largeMMW,@largeCoolingComponents,@largeHeatingComponents,@largeHeader;
    my @smallTe,@smallHeating,@smallCooling,@smallMMW,@smallCoolingComponents,@smallHeatingComponents,@smallHeader;
    my @subTe,@subHeating,@subCooling,@subMMW;
    my @largeHeatingUnscaled,@largeCoolingUnscaled;

    my $coolingFile = sprintf "%s_run%d.cooling", $largePrefix, $largeMap;
    my $heatingFile = sprintf "%s_run%d.heating", $largePrefix, $largeMap;
    my $mapFile = sprintf "%s_run%d.dat", $largePrefix, $largeMap;

    &readMap($mapFile,\@largeHeader,\@largeTe,\@largeHeating,\@largeCooling,\@largeMMW);
    &readComponentFile($heatingFile,\@largeTe,\@largeHeatingUnscaled,undef,\@largeHeatingComponents);
    &readComponentFile($coolingFile,\@largeTe,undef,\@largeCoolingUnscaled,\@largeCoolingComponents);

    $coolingFile = sprintf "%s_run%d.cooling", $smallPrefix, $smallMap;
    $heatingFile = sprintf "%s_run%d.heating", $smallPrefix, $smallMap;
    $mapFile = sprintf "%s_run%d.dat", $smallPrefix, $smallMap;

    &readMap($mapFile,\@smallHeader,\@smallTe,\@smallHeating,\@smallCooling,\@smallMMW);
    &readComponentFile($heatingFile,\@smallTe,undef,undef,\@smallHeatingComponents);
    &readComponentFile($coolingFile,\@smallTe,undef,undef,\@smallCoolingComponents);

    &subtractComponents('heating',\@largeHeating,\@largeHeatingUnscaled,\@largeHeatingComponents,\@smallHeatingComponents,\@largeTe,\@smallTe,\@subHeating);
    &subtractComponents('cooling',\@largeCooling,\@largeCoolingUnscaled,\@largeCoolingComponents,\@smallCoolingComponents,\@largeTe,\@smallTe,\@subCooling);
    &subtractValues('mmw',\@largeMMW,\@smallMMW,\@largeTe,\@smallTe,\@subMMW);

    &writeMap($largeMap,\@largeHeader,\@largeTe,\@subHeating,\@subCooling,\@subMMW);

    @largeTe = @largeHeating = @largeCooling = @largeMMW = @largeCoolingComponents = @largeHeatingComponents = @largeHeader = ();
    @smallTe = @smallHeating = @smallCooling = @smallMMW = @smallCoolingComponents = @smallHeatingComponents = @smallHeader = ();
    @subTe = @subHeating = @subCooling = @subMMW = ();
    @largeHeatingUnscaled = @largeCoolingUnscaled = ();
}

sub writeMap {
  my ($map,$headerPtr,$tePtr,$heatingPtr,$coolingPtr,$mmwPtr) = @_;

  my $mapFile = sprintf "%s_run%d.dat", $stagedPrefix, $map;

  printDebug(8,"Writing map: $mapFile.\n");

  open (OUT, ">", $mapFile) or die "Could not create $mapFile: $!\n";
  print OUT "# " . scalar (localtime) . "\n" or die "Could not write $mapFile: $!\n";
  print OUT "#\n" or die "Could not write $mapFile: $!\n";
  print OUT "# Subtracted Cooling Map\n" or die "Could not write $mapFile: $!\n";
  print OUT @$headerPtr or die "Could not write $mapFile: $!\n";
  for (my $q = 0;$q < @$tePtr;$q++) {
    printf OUT "%.6e\t%.6e\t%.6e\t%.6f\n",$$tePtr[$q],$$heatingPtr[$q],$$coolingPtr[$q],$$mmwPtr[$q] or die "Could not write $mapFile: $!\n";
  }
  close (OUT) or die "Could not finish $mapFile: $!\n";
}

sub subtractValues {
  my ($field,$largeValuePtr,$smallValuePtr,$largeTe,$smallTe,$subPointer) = @_;

    my $smallOffset = 0;

  TE: for (my $q = 0;$q < @{$largeTe};$q++) {
      unless ($$largeTe[$q] == $$smallTe[$q+$smallOffset]) {

	  my $foundSmall = 0;
	OFFSET: for (my $w = 0;$w < @{$smallTe};$w++) {
	    if ($$largeTe[$q] == $$smallTe[$w]) {
		$foundSmall = 1;
		$smallOffset = $w - $q;
		last OFFSET;
	    }
	}

	  if ($foundSmall) {
	      printDebug(9,"Switching offset for this map to $smallOffset.\n");
	  }
	  else {
	      die "Missing matching metal-free temperature $$largeTe[$q] for $field.\n";
	  }

      }

      printDebug(10,"Te: $$largeTe[$q]\n");
      $$subPointer[$q] = $$largeValuePtr[$q] - $$smallValuePtr[$q+$smallOffset];

      printDebug(10,"\tLarge value: $$largeValuePtr[$q]\t");
      printDebug(10,"\tSmall value: $$smallValuePtr[$q+$smallOffset]\n");

      printDebug(9,"Te: $$largeTe[$q], $field: $$subPointer[$q]\n");

  }
  
}

sub subtractComponents {
    my ($field,$largeValuePtr,$largeValueUnscaledPtr,$largeCompPtr,$smallCompPtr,$largeTe,$smallTe,$subPointer) = @_;

    my $smallOffset = 0;
    my $subCompPtr;
    my $scalingFactor;

  TE: for (my $q = 0;$q < @{$largeTe};$q++) {
      unless ($$largeTe[$q] == $$smallTe[$q+$smallOffset]) {

	  my $foundSmall = 0;
	OFFSET: for (my $w = 0;$w < @{$smallTe};$w++) {
	    if ($$largeTe[$q] == $$smallTe[$w]) {
		$foundSmall = 1;
		$smallOffset = $w - $q;
		last OFFSET;
	    }
	}

	  if ($foundSmall) {
	      printDebug(9,"Switching offset for this map to $smallOffset.\n");
	  }
	  else {
	      die "Missing matching metal-free temperature $$largeTe[$q] for $field.\n";
	  }

      }

      printDebug(10,"Te: $$largeTe[$q]\n");
      my $rawTotal = $$largeValueUnscaledPtr[$q];
      die "Missing $field total for T=$$largeTe[$q].\n" unless defined $rawTotal;
      if ($rawTotal == 0) {
          die "Normalized $field is nonzero but the raw total is zero for T=$$largeTe[$q].\n"
              if $$largeValuePtr[$q] != 0;
          $$subPointer[$q] = 0;
          next TE;
      }
      $scalingFactor = $$largeValuePtr[$q] / $rawTotal;
      printDebug(10,sprintf "Scaling factor: %e.\n",$scalingFactor);
      $$subPointer[$q] = 0.0;

      foreach $largeComponent (keys %{$$largeCompPtr[$q]}) {
	  my $tempKey = $largeComponent;
	  $tempKey =~ s/^\s+//;
	  $tempKey =~ s/\s+$//;

	  printDebug(10,"Comp: $largeComponent\n");
	  if (exists($$smallCompPtr[$q+$smallOffset]{$largeComponent})) {
	    unless ($metalComponentsOnly{$field}) {
	      $$subCompPtr[$q]{$largeComponent} = $$largeCompPtr[$q]{$largeComponent} - 
		  $$smallCompPtr[$q+$smallOffset]{$largeComponent};
	      printDebug(10,"\tLarge map: $$largeCompPtr[$q]{$largeComponent} \t ");
	      printDebug(10,"Small map: $$smallCompPtr[$q+$smallOffset]{$largeComponent}\n");
	    }
	  }
	  else {
	      unless ($omitComponents{$field}{$tempKey}) {
		  $$subCompPtr[$q]{$largeComponent} = $$largeCompPtr[$q]{$largeComponent};
		  printDebug(10,"\tLarge map: $$largeCompPtr[$q]{$largeComponent}\n");
	      }
	  }
	  $$subPointer[$q] += $$subCompPtr[$q]{$largeComponent}
	  if ($$subCompPtr[$q]{$largeComponent} > 0);
      }

      $$subPointer[$q] *= $scalingFactor;
      printDebug(9,"Te: $$largeTe[$q], $field: $$subPointer[$q]\n");

  }
}

sub getMapValues {
    my ($runFile,$headerLinesPtr,$storagePtr,$loopVarsPtr) = @_;
    print "Loading grid data: $runFile\n";
    open (my $fh, "<", $runFile) or die "Couldn't open $runFile: $!\n";
    my $seenHeader = 0;
    while (my $line = <$fh>) {
        chomp $line;
        push @$headerLinesPtr, $line;
        if ($line =~ /^#run(?:\t|$)/) {
            (undef, @$loopVarsPtr) = split /\t/, $line;
            $seenHeader = 1;
        }
        elsif ($line =~ /\S/ && $line !~ /^\s*#/) {
            my ($map, @values) = split /\t/, $line;
            die "Invalid map row in $runFile: $line\n"
                unless $seenHeader && $map =~ /^\d+$/ && @values == @$loopVarsPtr && !grep { !length($_) } @values;
            die "Duplicate map $map in $runFile.\n" if exists $$storagePtr{$map};
            my %coordinates;
            @coordinates{@$loopVarsPtr} = @values;
            $$storagePtr{$map}{loopVars} = \%coordinates;
        }
    }
    close $fh;
    die "No map rows in $runFile.\n" unless keys %$storagePtr;
}

sub assignMatches {
    my ($largeRunPointer,$smallRunPointer) = @_;

    print "Assigning matches.\n";

    my @matches = ();

    my @largeMaps = (sort {$a <=> $b} (keys %$largeRunPointer));
    my @smallMaps = (sort {$a <=> $b} (keys %$smallRunPointer));
    my @largeKeys = keys %{$$largeRunPointer{$largeMaps[0]}{loopVars}};
    my @smallKeys = keys %{$$smallRunPointer{$smallMaps[0]}{loopVars}};

    die "Small data set has more loop parameters than large data set.\n" 
	if (@smallKeys > @largeKeys);

    foreach $smallKey (@smallKeys) {
	die "Small data grid has loop parameter, $smallKey, and large data grid doesn't.\n"
	    unless (exists($$largeRunPointer{$largeMaps[0]}{loopVars}{$smallKey}));
    }

    foreach $largeMap (@largeMaps) {
      SEARCH: foreach $smallMap (@smallMaps) {
	  my $match = 0;
	  foreach $smallKey (@smallKeys) {
	      if ($$largeRunPointer{$largeMap}{loopVars}{$smallKey} == 
		  $$smallRunPointer{$smallMap}{loopVars}{$smallKey}) {
		  $match++;
	      }
	      else {
		  next SEARCH;
	      }
	  }
	  if ($match == scalar @smallKeys) {
	      $$largeRunPointer{$largeMap}{match} = $smallMap;
	      printDebug(1,"Large map $largeMap matches small map $smallMap.\n");
	      last SEARCH;
	  }
      }
	printf "Matching %d to %d.\r",$largeMap,$$largeRunPointer{$largeMap}{match};
	die "No match found for map $largeMap.\n" 
	    unless (exists($$largeRunPointer{$largeMap}{match}));
    }
}

sub finiteNumber {
    my ($value) = @_;
    return defined($value) && looks_like_number($value) && isfinite($value);
}

sub readComponentFile {
    my ($mapFile,$mapTemperatures,$heatingPtr,$coolingPtr,$componentPtr) = @_;
    my @lines;
    my $fractionTotalColumn;

    open (MAP,"<$mapFile") or die "Couldn't open $mapFile.\n";
    while (my $line = <MAP>) {
        $line =~ s/^\s+//;
        # Stock Cloudy reports component fractions after an advective column.
        # Historical four-column saves used absolute rates.
        if ($line =~ /^#depth[^\t]*\tTemp[^\t]*\tHtot[^\t]*\tCtot[^\t]*\tAdve [^\t]*\t(heat|cool) fracs\s*$/i) {
            $fractionTotalColumn = lc($1) eq 'heat' ? 2 : 3;
        }
        next unless $line =~ /^[+-]?(?:\d|\.\d|nan\b|inf(?:inity)?\b)/i;
        chomp $line;
        push @lines, $line;
    }
    close (MAP);

    die "No component rows in $mapFile.\n" unless @lines;
    my $row = 0;
    # Get the last iteration at each temperature.
    for (my $q = 0; $q < @lines; $q++) {
        my @fields = split /\t/, $lines[$q];
        my $fixedColumns = defined($fractionTotalColumn) ? 5 : 4;
        die "Invalid numerical columns in $mapFile.\n"
            if @fields < $fixedColumns || grep { !finiteNumber($_) } @fields[0 .. $fixedColumns-1];
        if ($q < $#lines) {
            my @nextFields = split /\t/, $lines[$q+1];
            next if $fields[1] == $nextFields[1];
        }
        my (undef, $temperature, $heating, $cooling) = @fields;
        if (defined $fractionTotalColumn) {
            # Cloudy saves temperatures to five significant digits.
            my $expected = $$mapTemperatures[$row];
            die "Unexpected component temperature $temperature at row " . ($row+1) . " of $mapFile.\n"
                unless defined($expected) && abs($temperature-$expected) <= 5.1e-5 * abs($expected);
        }
        $row++;
        push @$heatingPtr, $heating;
        push @$coolingPtr, $cooling;

        my %components;
        if (defined $fractionTotalColumn) {
            my $total = $fields[$fractionTotalColumn];
            die "Invalid total or incomplete component pairs in $mapFile at T=$temperature.\n"
                unless (@fields - 5) % 2 == 0;
            my $resolved = 0;
            for (my $i = 5; $i < @fields; $i += 2) {
                my ($label, $fraction) = @fields[$i, $i+1];
                $label =~ s/^\s+|\s+$//g;
                die "Invalid component in $mapFile at T=$temperature.\n"
                    unless length($label) && finiteNumber($fraction);
                $resolved = 1 if $fraction > 0;
                $components{$label} += $fraction * $total;
            }
            die "Positive total with no resolved positive component fractions in $mapFile at T=$temperature.\n"
                if $total > 0 && !$resolved;
        }
        else {
            splice @fields, 0, 4;
            while (my $component = shift @fields) {
                my $strength = shift @fields;
                die "Invalid component strength in $mapFile at T=$temperature.\n"
                    unless finiteNumber($strength);
                $components{$component} = $strength;
            }
        }
        push @$componentPtr, \%components;
    }
    die "Component and map temperature counts differ for $mapFile.\n"
        if defined($fractionTotalColumn) && $row != @$mapTemperatures;
}

sub readMap {
    my ($mapFile,$headerPtr,$tePtr,$heatingPtr,$coolingPtr,$mmwPtr) = @_;

    open (MAP,"<$mapFile") or die "Couldn't open $mapFile.\n";
    while (my $line  = <MAP>) {
	if ($line =~ /^\#/) {
	    push @$headerPtr,$line;
	}
	else {
	    chomp $line;
            next unless $line =~ /\S/;
	    my @onLine = split /\t/,$line;
            die "Invalid numerical row in $mapFile: $line\n"
                if @onLine < 4 || grep { !finiteNumber($_) } @onLine[0..3];
            unless (($onLine[1] == 0) && ($onLine[2] == 0) && ($onLine[3] == 0)) {
                push @$tePtr, $onLine[0];
                push @$heatingPtr, $onLine[1];
                push @$coolingPtr, $onLine[2];
                push @$mmwPtr, $onLine[3];
            }
	}
    }
    close (MAP);
}

sub printDebug {
    my ($level,$string) = @_;

    print $string if ($debug >= $level);
}
