<?php
// Hawkins Lab - Intelligence Briefing Portal
// VULNERABILITY: Remote File Inclusion (RFI)
?>
<!DOCTYPE html>
<html>
<head>
    <title>HNL | Intelligence Brief</title>
    <style>
        body { background: #0a0c10; color: #d1d1d1; font-family: 'Courier New', monospace; padding: 50px; }
        .terminal { border: 1px solid #444; padding: 20px; background: #000; box-shadow: 0 0 15px rgba(139, 0, 0, 0.5); }
        .warning { color: #8b0000; font-weight: bold; text-transform: uppercase; }
    </style>
</head>
<body>
    <div class="terminal">
        <p class="warning">SECURE TERMINAL - LEVEL 4 ACCESS REQUIRED</p>
        <hr>
        <h2>Intelligence Report Viewer</h2>
        <p>Loading document: <?php echo $_GET['file'] ?? 'none'; ?></p>
        
        <div style="border: 1px dashed #333; padding: 15px; margin-top: 20px;">
            <?php
                $file = $_GET['file'];
                if(isset($file)) {
                    // UNSAFE: Directly including user input
		    file_exists($file);
                    include($file);
                } else {
                    echo "Select a brief to load (e.g., intel.php?file=project_overview.txt)";
                }
            ?>
        </div>
    </div>
</body>
</html>